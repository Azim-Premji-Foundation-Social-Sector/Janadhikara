# Copyright (c) 2026, tech4socialsector@azimpremjifoundation.org and contributors
# For license information, please see license.txt

import math
import random

import frappe
from frappe import _
from frappe.utils import now_datetime

from janadhikara.naming import autoname_with_code
from janadhikara.urban_mis.doctype.urban_settlement.urban_settlement import refresh_counts
from janadhikara.urban_mis.record import UrbanRecord, check_staff, is_office_user

# What has to be filled before a street is approved for listing.
NEEDED_FOR_APPROVAL = (
	"street_name",
	"start_point",
	"end_point",
	"street_line",
	"area_coordinator",
	"community_organiser_staff",
)
# What a CO or AC in the field may change on a street: its line (walked or drawn), what could not be captured, and (the
# AC only) the sign-off. The rest is set by the office.
FIELD_STAFF_FIELDS = {"street_line", "unable_to_capture", "ac_check"}
RECHECK_SHARE = 0.05  # about 5 in 100 households are rechecked before the AC signs a street off
OPEN_REVIEW = ("To recheck", "Sent back", "Corrected")


def is_cluster_mis(cluster):
	"""The cluster's MIS Coordinator: sets up and approves its streets, as the office does."""
	return bool(cluster) and frappe.db.get_value("Cluster", cluster, "mis_coordinator") == frappe.session.user


def is_street_ac(street):
	"""The street's AC, or the office."""
	if is_office_user():
		return True
	return (
		bool(street)
		and frappe.db.get_value("Urban Street", street, "area_coordinator") == frappe.session.user
	)


class UrbanStreet(UrbanRecord):
	def autoname(self):
		autoname_with_code(self, "URB-ST-", "street_code")

	def validate(self):
		super().validate()
		if not self.is_new() and not (is_office_user() or is_cluster_mis(self.cluster)):
			self.only_field_staff_fields_changed()
		if self.community_organiser_staff:
			self.community_organiser = check_staff(
				self.community_organiser_staff,
				"Community Organiser",
				_("CO allotted"),
				partner=self.partner_organization,
			)
		else:
			self.community_organiser = None
		if self.street_line and (self.is_new() or self.has_value_changed("street_line")):
			self.line_recorded_by, self.line_recorded_on = frappe.session.user, now_datetime()
		elif not self.street_line:
			self.line_recorded_by = self.line_recorded_on = None
		if self.approved and (self.is_new() or self.has_value_changed("approved")):
			self.check_approval()
		if self.is_new() or self.has_value_changed("ac_check"):
			self.check_sign_off()
		self.set_listing_status()

	def check_sign_off(self):
		if not self.ac_check:
			self.signed_off_by = self.signed_off_on = None
			return
		if not (is_office_user() or self.area_coordinator == frappe.session.user):
			frappe.throw(_("Only the street's AC can sign it off."))
		if self.is_new():
			frappe.throw(_("Save the street and list its households first."))
		if self.ac_check == "Pick houses to recheck":
			self.signed_off_by = self.signed_off_on = None
			if not self.recheck_picked_on:
				pick_rechecks(self)
		elif self.ac_check == "Signed off":
			if not self.recheck_picked_on:
				frappe.throw(_("Pick houses to recheck first, and recheck them."))
			still = frappe.get_all(
				"Urban Household",
				filters={"street": self.name, "review_status": ["in", OPEN_REVIEW]},
				pluck="household_label",
			)
			if still:
				frappe.throw(
					_("Recheck these households first (mark each Checked): {0}").format(", ".join(still)),
					title=_("Not ready to sign off"),
				)
			self.signed_off_by, self.signed_off_on = frappe.session.user, now_datetime()

	def set_listing_status(self):
		households = 0 if self.is_new() else frappe.db.count("Urban Household", {"street": self.name})
		self.households_listed = households
		self.rechecks_open = (
			0
			if self.is_new()
			else frappe.db.count(
				"Urban Household", {"street": self.name, "review_status": ["in", OPEN_REVIEW]}
			)
		)
		self.listing_status = street_status(households, self.ac_check, self.recheck_picked_on)

	def only_field_staff_fields_changed(self):
		before = self.get_doc_before_save()
		if not before:
			return
		for df in self.meta.fields:
			if (
				df.fieldname in FIELD_STAFF_FIELDS
				or df.read_only
				or df.fieldtype in ("Section Break", "Column Break", "Tab Break")
			):
				continue
			if (before.get(df.fieldname) or None) != (self.get(df.fieldname) or None):
				frappe.throw(
					_(
						"On a street you can change only its line on the map and, if you are its AC, the sign-off. Ask the MIS Coordinator for other changes."
					)
				)

	def check_approval(self):
		if not (is_office_user() or is_cluster_mis(self.cluster)):
			frappe.throw(_("Only the MIS Coordinator can approve a street."))
		missing = [_(self.meta.get_label(f)) for f in NEEDED_FOR_APPROVAL if not self.get(f)]
		if missing:
			frappe.throw(
				_("Fill these before approving the street: {0}").format(", ".join(missing)),
				title=_("Not ready for approval"),
			)

	def on_update(self):
		if (
			self.is_new()
			or self.has_value_changed("community_organiser_staff")
			or self.has_value_changed("street_name")
		):
			from janadhikara.urban_mis.staff import rebuild_staff_register

			rebuild_staff_register()
		refresh_counts(self.settlement)
		before = self.get_doc_before_save()
		if before and before.settlement != self.settlement:
			refresh_counts(before.settlement)

	def after_delete(self):
		refresh_counts(self.settlement)
		from janadhikara.urban_mis.staff import rebuild_staff_register

		rebuild_staff_register()


def street_status(households, ac_check, picked_on):
	if ac_check == "Signed off":
		return "Signed off"
	if not households:
		return "Not started"
	return "Recheck in progress" if picked_on else "Listing in progress"


def pick_rechecks(street):
	"""About 5 in 100 of the street's households (at least one), chosen at random, go to the AC for a recheck."""
	from janadhikara.urban_mis.doctype.urban_household.urban_household import update_review_task

	households = frappe.get_all("Urban Household", filters={"street": street.name}, pluck="name")
	if not households:
		frappe.throw(_("No households are listed on this street yet."))
	picked = random.sample(households, max(1, math.ceil(len(households) * RECHECK_SHARE)))
	for name in picked:
		frappe.db.set_value("Urban Household", name, "review_status", "To recheck", update_modified=False)
		update_review_task(frappe.get_doc("Urban Household", name))
	street.recheck_picked_on = now_datetime()
	frappe.msgprint(
		_("{0} of {1} households picked for a recheck. They are in your work list.").format(
			len(picked), len(households)
		),
		alert=True,
	)


def refresh_street_count(street):
	"""The households of a street, those still to recheck, and the listing status worked out from them."""
	if street and frappe.db.exists("Urban Street", street):
		ac_check, picked_on = frappe.db.get_value("Urban Street", street, ["ac_check", "recheck_picked_on"])
		households = frappe.db.count("Urban Household", {"street": street})
		frappe.db.set_value(
			"Urban Street",
			street,
			{
				"households_listed": households,
				"rechecks_open": frappe.db.count(
					"Urban Household", {"street": street, "review_status": ["in", OPEN_REVIEW]}
				),
				"listing_status": street_status(households, ac_check, picked_on),
			},
			update_modified=False,
		)
