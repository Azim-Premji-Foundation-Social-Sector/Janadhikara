# Copyright (c) 2026, tech4socialsector@azimpremjifoundation.org and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import now_datetime

from janadhikara.naming import autoname_with_code
from janadhikara.urban_mis.doctype.urban_settlement.urban_settlement import refresh_counts
from janadhikara.urban_mis.record import UrbanRecord, is_office_user

# What has to be filled before a street is approved for listing.
NEEDED_FOR_APPROVAL = (
	"street_name",
	"start_point",
	"end_point",
	"street_line",
	"area_coordinator",
	"community_organiser",
)
# What a CO or AC in the field may change on a street: its line (walked or drawn) and the listing status. The rest is
# set by the office.
FIELD_STAFF_FIELDS = {"listing_status", "street_line"}


class UrbanStreet(UrbanRecord):
	def autoname(self):
		autoname_with_code(self, "URB-ST-", "street_code")

	def validate(self):
		super().validate()
		if not self.is_new() and not is_office_user():
			self.only_listing_status_changed()
		if self.street_line and (self.is_new() or self.has_value_changed("street_line")):
			self.line_recorded_by, self.line_recorded_on = frappe.session.user, now_datetime()
		elif not self.street_line:
			self.line_recorded_by = self.line_recorded_on = None
		if self.approved and (self.is_new() or self.has_value_changed("approved")):
			self.check_approval()

	def only_listing_status_changed(self):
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
						"On a street you can change only its line on the map and the line-listing status. Ask the MIS Coordinator for other changes."
					)
				)

	def check_approval(self):
		if not is_office_user():
			frappe.throw(_("Only the MIS Coordinator can approve a street."))
		missing = [_(self.meta.get_label(f)) for f in NEEDED_FOR_APPROVAL if not self.get(f)]
		if missing:
			frappe.throw(
				_("Fill these before approving the street: {0}").format(", ".join(missing)),
				title=_("Not ready for approval"),
			)

	def on_update(self):
		refresh_counts(self.settlement)
		before = self.get_doc_before_save()
		if before and before.settlement != self.settlement:
			refresh_counts(before.settlement)

	def after_delete(self):
		refresh_counts(self.settlement)


def refresh_street_count(street):
	if street and frappe.db.exists("Urban Street", street):
		frappe.db.set_value(
			"Urban Street",
			street,
			"households_listed",
			frappe.db.count("Urban Household", {"street": street}),
			update_modified=False,
		)
