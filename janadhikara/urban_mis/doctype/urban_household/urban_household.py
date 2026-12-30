# Copyright (c) 2026, tech4socialsector@azimpremjifoundation.org and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.naming import make_autoname
from frappe.utils import add_days, cint, get_datetime, getdate, nowdate, nowtime

from janadhikara.urban_mis.doctype.urban_settlement.urban_settlement import refresh_counts
from janadhikara.urban_mis.doctype.urban_street.urban_street import refresh_street_count
from janadhikara.urban_mis.record import UrbanRecord, set_point

DOOR_CLOSED_LIMIT = 3  # after three visits the house is closed
NEEDS_REMARK = {"Vacant house"}
NEEDS_REMARK_AVAILABILITY = {"Refused to respond", "Unsafe to continue"}
DONE = ("Completed", "Validated")
VISIT_MARK = "<!-- urban-visit -->"  # marks the work-list task this form raises for a visit


class UrbanHousehold(UrbanRecord):
	def autoname(self):
		self.name = make_autoname("URB-HH-.#####", self.doctype)
		self.hhid = self.name

	def validate(self):
		if self.is_new():
			self.check_street_approved()
		super().validate()
		if not self.assigned_worker and frappe.session.user != "Guest":
			self.assigned_worker = frappe.session.user
		set_point(self)
		self.count_door_closed_visits()
		self.check_family()
		self.check_remarks()
		self.persons_count = 0 if self.is_new() else frappe.db.count("Urban Person", {"household": self.name})
		self.household_label = household_label(self)
		if self.validation_status in DONE and (self.is_new() or self.has_value_changed("validation_status")):
			self.check_complete()

	def check_street_approved(self):
		if not self.street:
			frappe.throw(_("Open the street and add the household from there."))
		if not frappe.db.get_value("Urban Street", self.street, "approved"):
			frappe.throw(
				_("This street is not approved yet. Listing starts once the MIS Coordinator approves it.")
			)

	def count_door_closed_visits(self):
		"""Door closed: one visit a day, with the date, added by the app. After three the house is closed."""
		if self.household_status == "Door closed":
			today = getdate(nowdate())
			visited_today = any(getdate(v.visit_date) == today for v in self.door_closed_visits or [])
			if not visited_today and len(self.door_closed_visits or []) < DOOR_CLOSED_LIMIT:
				self.append(
					"door_closed_visits",
					{"visit_date": today, "visit_time": nowtime(), "visited_by": frappe.session.user},
				)
				if len(self.door_closed_visits) == DOOR_CLOSED_LIMIT:
					frappe.msgprint(
						_("This was the third visit: the house is now closed. No more visits are needed."),
						alert=True,
					)
		self.door_closed_count = len(self.door_closed_visits or [])

	def check_family(self):
		if self.availability != "Going ahead" or self.household_status != "Occupied":
			return
		if self.no_phone:
			self.phone_number = None
		elif not self.phone_number:
			frappe.throw(_("Enter the respondent's 10-digit phone number, or tick No phone."))
		elif frappe.db.exists(
			"Urban Household", {"phone_number": self.phone_number, "name": ["!=", self.name or ""]}
		):
			frappe.msgprint(
				_(
					"This phone number is already on another household. Check that the family is not listed twice."
				),
				indicator="orange",
				alert=True,
			)
		count = cint(self.member_count)
		if count < 1:
			frappe.throw(_("The number of members must be at least 1."))
		if count > 15:
			frappe.msgprint(
				_("{0} members is a lot for one family. Check the number.").format(count),
				indicator="orange",
				alert=True,
			)

	def check_remarks(self):
		needs = self.household_status in NEEDS_REMARK or (
			self.household_status == "Occupied" and self.availability in NEEDS_REMARK_AVAILABILITY
		)
		if needs and not (self.general_remarks or "").strip():
			frappe.throw(
				_(
					"Write a general remark: for a vacant house, how long it has been empty; for a refusal, the reason if they gave one; for an unsafe visit, what happened."
				)
			)

	def check_complete(self):
		"""Completed (or Validated) only when the family is fully listed: as many person records as members, at least one
		adult, and the consent of every adult recorded or Pending."""
		if self.household_status != "Occupied" or self.availability != "Going ahead":
			return
		persons = frappe.get_all(
			"Urban Person", filters={"household": self.name}, fields=["name", "member_name", "age"]
		)
		problems = []
		if len(persons) != cint(self.member_count):
			problems.append(
				_("There are {0} person records for {1} members.").format(
					len(persons), cint(self.member_count)
				)
			)
		adults = [p for p in persons if cint(p.age) >= 18]
		if persons and not adults:
			problems.append(_("At least one member must be an adult."))
		with_consent = set(frappe.get_all("Urban Consent", filters={"household": self.name}, pluck="person"))
		without = [p.member_name for p in adults if p.name not in with_consent]
		if without:
			problems.append(_("Record the consent (or Pending) of: {0}").format(", ".join(without)))
		if problems:
			frappe.throw(
				"<br>".join(f"• {p}" for p in problems)
				+ "<br>"
				+ _("Choose Partially Completed and finish on the next visit."),
				title=_("Not complete yet"),
			)

	def on_update(self):
		refresh_street_count(self.street)
		refresh_counts(self.settlement)
		before = self.get_doc_before_save()
		if before and before.street != self.street:
			refresh_street_count(before.street)
			refresh_counts(before.settlement)
		update_visit_task(self)

	def after_delete(self):
		refresh_street_count(self.street)
		refresh_counts(self.settlement)


def household_label(doc):
	"""How a household is shown when picked: its ID, the respondent and the start of the address."""
	parts = [doc.hhid, doc.respondent_name]
	if doc.address:
		parts.append(doc.address.strip().splitlines()[0][:40])
	return " · ".join(p for p in parts if p) or None


def refresh_persons_count(household):
	if household and frappe.db.exists("Urban Household", household):
		frappe.db.set_value(
			"Urban Household",
			household,
			"persons_count",
			frappe.db.count("Urban Person", {"household": household}),
			update_modified=False,
		)


# --- The CO's work list ------------------------------------------------------------------------------------------
# A family that asks for another day (Revisit later), and a closed door not yet visited three times, give the CO a
# task for the next visit. It closes once the visit no longer needs repeating.


def _visit_due(doc):
	"""(date, time, text) of the visit still to be made, or None."""
	if doc.household_status == "Occupied" and doc.availability == "Revisit later" and doc.revisit_at:
		at = get_datetime(doc.revisit_at)
		return (
			at.date(),
			at.strftime("%H:%M:%S"),
			_("Revisit {0} on {1} at {2}, as the family asked").format(
				doc.household_label or doc.name, frappe.format(at.date(), "Date"), at.strftime("%H:%M")
			),
		)
	if doc.household_status == "Door closed" and cint(doc.door_closed_count) < DOOR_CLOSED_LIMIT:
		return (
			add_days(nowdate(), 1),
			None,
			_(
				"Door closed at {0}: visit again ({1} of {2} visits made). Ask the neighbours when the family is home."
			).format(doc.household_label or doc.name, cint(doc.door_closed_count), DOOR_CLOSED_LIMIT),
		)
	return None


def update_visit_task(doc):
	user = doc.assigned_worker
	open_tasks = frappe.get_all(
		"ToDo",
		filters={
			"reference_type": doc.doctype,
			"reference_name": doc.name,
			"status": "Open",
			"description": ["like", f"%{VISIT_MARK}%"],
		},
		fields=["name", "date", "allocated_to"],
	)
	due = _visit_due(doc) if user and frappe.db.get_value("User", user, "enabled") else None
	keep = None
	if due:
		date, time, text = due
		keep = next(
			(t for t in open_tasks if t.allocated_to == user and getdate(t.date) == getdate(date)), None
		)
		if not keep:
			frappe.get_doc(
				{
					"doctype": "ToDo",
					"allocated_to": user,
					"reference_type": doc.doctype,
					"reference_name": doc.name,
					"description": f"{text}{VISIT_MARK}",
					"date": date,
					"task_time": time,
					"priority": "Medium",
					"assigned_by": frappe.session.user,
				}
			).insert(ignore_permissions=True)
	frappe.flags.janadhikara_system_close = True  # Frappe tells the assignee itself; don't say it twice
	try:
		for task in open_tasks:
			if keep and task.name == keep.name:
				continue
			todo = frappe.get_doc("ToDo", task.name)
			todo.status = "Closed"
			todo.save(ignore_permissions=True)
	finally:
		frappe.flags.janadhikara_system_close = False
