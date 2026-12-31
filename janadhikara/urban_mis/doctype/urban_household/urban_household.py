# Copyright (c) 2026, tech4socialsector@azimpremjifoundation.org and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.naming import make_autoname
from frappe.utils import add_days, cint, get_datetime, getdate, nowdate, nowtime

from janadhikara.urban_mis.doctype.urban_settlement.urban_settlement import refresh_counts
from janadhikara.urban_mis.doctype.urban_street.urban_street import is_street_ac, refresh_street_count
from janadhikara.urban_mis.record import UrbanRecord, count_answers, set_point, unable_marked

DOOR_CLOSED_LIMIT = 3  # after three visits the house is closed
NEEDS_REMARK = {"Vacant house"}
NEEDS_REMARK_AVAILABILITY = {"Refused to respond", "Unsafe to continue"}
VISIT_MARK = "<!-- urban-visit -->"  # marks the work-list task this form raises for a visit
RECHECK_MARK = "<!-- urban-recheck -->"  # the AC's task to recheck a household
CORRECTION_MARK = "<!-- urban-correction -->"  # the CO's task to correct a household sent back
AC_STATUSES = {
	"To recheck",
	"Checked",
	"Sent back",
}  # set by the street's AC (To recheck: usually by the app)


class UrbanHousehold(UrbanRecord):
	def autoname(self):
		self.name = make_autoname("URB-HH-.#####", self.doctype)
		self.hhid = self.name

	def validate(self):
		if self.is_new():
			self.check_street_approved()
		super().validate()
		if not self.assigned_worker and self.street:  # the street's CO, else whoever is listing it
			self.assigned_worker = frappe.db.get_value("Urban Street", self.street, "community_organiser")
		if not self.assigned_worker and frappe.session.user != "Guest":
			self.assigned_worker = frappe.session.user
		set_point(self)
		self.count_door_closed_visits()
		self.check_family()
		self.check_remarks()
		self.persons_count = 0 if self.is_new() else frappe.db.count("Urban Person", {"household": self.name})
		self.household_label = household_label(self)
		self.check_review()

	def not_asked(self):
		return {"phone_number"} if self.no_phone else set()

	def set_answer_counts(self):
		"""The household's own questions and those of its person records."""
		filled, unable, blank = count_answers(self)
		if not self.is_new():
			for p in frappe.get_all(
				"Urban Person",
				filters={"household": self.name},
				fields=["answers_filled", "answers_unable", "answers_blank"],
			):
				filled, unable, blank = (
					filled + cint(p.answers_filled),
					unable + cint(p.answers_unable),
					blank + cint(p.answers_blank),
				)
		self.answers_filled, self.answers_unable, self.answers_blank = filled, unable, blank

	def check_review(self):
		"""The AC's check. Only the street's AC (or the office) sets To recheck, Checked or Sent back; when the CO saves
		a household that was sent back, the app marks it Corrected for the AC to look at again."""
		before = self.get_doc_before_save()
		was = before.review_status if before else None
		if self.review_status != was:
			if not is_street_ac(self.street):
				if self.review_status == "Corrected" and was == "Sent back":
					pass
				else:
					frappe.throw(_("Only the street's AC can change the AC check."))
			elif self.review_status not in AC_STATUSES and self.review_status:
				frappe.throw(_("Corrected is set by the app when the CO saves the household."))
		elif was == "Sent back" and not is_street_ac(self.street) and self.has_changes():
			self.review_status = "Corrected"
		if self.review_status not in ("Sent back", "Corrected"):
			self.review_note = None

	def has_changes(self):
		before = self.get_doc_before_save()
		skip = {"modified", "modified_by", "review_status"}
		return any(
			(before.get(df.fieldname) or None) != (self.get(df.fieldname) or None)
			for df in self.meta.fields
			if df.fieldname not in skip
			and not df.read_only
			and df.fieldtype not in ("Table", "Section Break", "Column Break", "Tab Break")
		)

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
		marked = unable_marked(self)
		if self.no_phone:
			self.phone_number = None
		elif not self.phone_number and "phone_number" not in marked:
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
		if "member_count" in marked:
			return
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

	def on_update(self):
		refresh_street_count(self.street)
		refresh_counts(self.settlement)
		before = self.get_doc_before_save()
		if before and before.street != self.street:
			refresh_street_count(before.street)
			refresh_counts(before.settlement)
		update_visit_task(self)
		update_review_task(self)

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
	"""The person records of a household, and the answers counted over the household and its persons."""
	if household and frappe.db.exists("Urban Household", household):
		doc = frappe.get_doc("Urban Household", household)
		doc.set_answer_counts()
		frappe.db.set_value(
			"Urban Household",
			household,
			{
				"persons_count": frappe.db.count("Urban Person", {"household": household}),
				"answers_filled": doc.answers_filled,
				"answers_unable": doc.answers_unable,
				"answers_blank": doc.answers_blank,
			},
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
	due = _visit_due(doc) if user and frappe.db.get_value("User", user, "enabled") else None
	sync_task(doc, VISIT_MARK, user, due)


def update_review_task(doc):
	"""To recheck or Corrected: a task for the street's AC. Sent back: a task for the CO. Otherwise neither."""
	label = doc.household_label or doc.name
	ac = frappe.db.get_value("Urban Street", doc.street, "area_coordinator") if doc.street else None
	recheck = None
	if doc.review_status == "To recheck":
		recheck = (nowdate(), None, _("Recheck household {0} before signing off the street").format(label))
	elif doc.review_status == "Corrected":
		recheck = (nowdate(), None, _("Check the correction made to household {0}").format(label))
	sync_task(doc, RECHECK_MARK, ac, recheck if ac and _enabled(ac) else None, same_day=False)
	correction = None
	if doc.review_status == "Sent back":
		note = f": {doc.review_note}" if doc.review_note else ""
		correction = (add_days(nowdate(), 2), None, _("Correct household {0}{1}").format(label, note))
	user = doc.assigned_worker
	sync_task(doc, CORRECTION_MARK, user, correction if user and _enabled(user) else None, same_day=False)


def _enabled(user):
	return bool(frappe.db.get_value("User", user, "enabled"))


def sync_task(doc, mark, user, due, same_day=True):
	"""Keep exactly one open work-list task with this mark for the record: for user (on due's date when same_day), or
	none."""
	open_tasks = frappe.get_all(
		"ToDo",
		filters={
			"reference_type": doc.doctype,
			"reference_name": doc.name,
			"status": "Open",
			"description": ["like", f"%{mark}%"],
		},
		fields=["name", "date", "allocated_to"],
	)
	keep = None
	if due:
		date, time, text = due
		keep = next(
			(
				t
				for t in open_tasks
				if t.allocated_to == user and (not same_day or getdate(t.date) == getdate(date))
			),
			None,
		)
		if not keep:
			frappe.get_doc(
				{
					"doctype": "ToDo",
					"allocated_to": user,
					"reference_type": doc.doctype,
					"reference_name": doc.name,
					"description": f"{text}{mark}",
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
