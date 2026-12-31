# Copyright (c) 2026, tech4socialsector@azimpremjifoundation.org and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import cint

from janadhikara.urban_mis.record import UrbanRecord

NEEDS_PROOF = {"Signed form", "Photo with the form"}


class UrbanConsent(UrbanRecord):
	def validate(self):
		super().validate()
		if not self.person:
			frappe.throw(_("Pick the person whose consent this is."))
		household, age = frappe.db.get_value("Urban Person", self.person, ["household", "age"]) or (
			None,
			None,
		)
		if not self.household:
			self.household = household
		if household != self.household:
			frappe.throw(_("{0} is not a member of this household.").format(self.person_name or self.person))
		if cint(age) < 18:
			frappe.throw(_("Consent is recorded for adults only: a parent's consent covers the children."))
		other = frappe.db.get_value(
			"Urban Consent", {"person": self.person, "name": ["!=", self.name or ""]}, "name"
		)
		if other:
			frappe.throw(
				_("This person's consent is already recorded ({0}). Update that record instead.").format(
					other
				)
			)
		if self.consent_status == "Given" and self.consent_method in NEEDS_PROOF and not self.proof:
			frappe.throw(_("Attach the signed form or the photo."))
		if self.consent_status != "Given":
			self.consent_method = self.proof = None
