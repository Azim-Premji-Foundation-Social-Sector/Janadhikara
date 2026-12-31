# Copyright (c) 2026, tech4socialsector@azimpremjifoundation.org and contributors
# For license information, please see license.txt

import frappe
from frappe import _

from janadhikara.naming import autoname_with_code
from janadhikara.urban_mis.record import UrbanRecord, check_staff, set_point


class UrbanSettlement(UrbanRecord):
	def autoname(self):
		autoname_with_code(self, "URB-SET-", "settlement_code")

	def validate(self):
		super().validate()
		set_point(self)
		self.check_city_and_partner()
		if self.is_new() and not self.area_coordinator_staff and self.cluster:
			self.area_coordinator_staff = frappe.db.get_value("Cluster", self.cluster, "default_ac_staff")
		if self.area_coordinator_staff:
			self.area_coordinator = check_staff(
				self.area_coordinator_staff,
				"Area Coordinator",
				_("Area Coordinator allotted"),
				city=self.city,
			)
		else:
			self.area_coordinator = None
		if self.is_new():
			self.listing_status = "Not started"
		if len(self.street_photos or []) > 3:
			frappe.throw(_("Add up to three street view photos."))

	def check_city_and_partner(self):
		"""City comes from the cluster; the partner must work in that city."""
		if self.cluster:
			self.city = frappe.db.get_value("Cluster", self.cluster, "city")
			if not self.city:
				frappe.throw(
					_(
						"Cluster {0} has no city yet. Open it in the Cluster list and pick its city first."
					).format(self.cluster)
				)
		if self.partner_organization:
			partner_city, kind = frappe.db.get_value(
				"Partner Details", self.partner_organization, ["city", "partner_type"]
			)
			if kind != "Implementing partner":
				frappe.throw(
					_(
						"{0} is not an implementing partner. A settlement's partner is the one doing the work on the ground."
					).format(self.organization_name or self.partner_organization)
				)
			if partner_city and partner_city != self.city:
				frappe.throw(
					_("{0} works in {1}, but this settlement is in {2}.").format(
						self.organization_name or self.partner_organization, partner_city, self.city
					)
				)

	def on_update(self):
		if (
			self.is_new()
			or self.has_value_changed("area_coordinator_staff")
			or self.has_value_changed("settlement_name")
		):
			rebuild_staff_register()

	def after_delete(self):
		rebuild_staff_register()


def rebuild_staff_register():
	from janadhikara.urban_mis.staff import rebuild_staff_register as rebuild

	rebuild()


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
