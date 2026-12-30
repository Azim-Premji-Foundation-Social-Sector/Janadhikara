# Copyright (c) 2026, tech4socialsector@azimpremjifoundation.org and contributors
# For license information, please see license.txt

import frappe

from janadhikara.naming import autoname_with_code
from janadhikara.urban_mis.record import UrbanRecord, set_point


class UrbanSettlement(UrbanRecord):
	def autoname(self):
		autoname_with_code(self, "URB-SET-", "settlement_code")

	def validate(self):
		super().validate()
		set_point(self)
		if self.is_new():
			self.listing_status = "Not started"
		if len(self.street_photos or []) > 3:
			frappe.throw(frappe._("Add up to three street view photos."))


def refresh_counts(settlement):
	"""The streets of a settlement, those the AC has signed off, the households listed in it and the listing status
	worked out from them, kept up to date by the app."""
	if not settlement or not frappe.db.exists("Urban Settlement", settlement):
		return
	streets = frappe.db.count("Urban Street", {"settlement": settlement})
	signed_off = frappe.db.count("Urban Street", {"settlement": settlement, "ac_check": "Signed off"})
	households = frappe.db.count("Urban Household", {"settlement": settlement})
	frappe.db.set_value(
		"Urban Settlement",
		settlement,
		{
			"streets_count": streets,
			"streets_signed_off": signed_off,
			"households_listed": households,
			"listing_status": settlement_status(streets, signed_off, households),
		},
		update_modified=False,
	)


def settlement_status(streets, signed_off, households):
	if streets and signed_off == streets:
		return "All streets signed off"
	return "Listing in progress" if households else "Not started"
