# Copyright (c) 2026, tech4socialsector@azimpremjifoundation.org and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class UrbanStaffRegister(Document):
	"""Rebuilt by the app (janadhikara.urban_mis.staff): never saved from a form."""

	def validate(self):
		frappe.throw(
			_(
				"The staff register is kept by the app. Change the person in their partner's record (Staff tab)."
			)
		)
