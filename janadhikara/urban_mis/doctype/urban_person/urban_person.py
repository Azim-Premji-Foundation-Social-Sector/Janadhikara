# Copyright (c) 2026, tech4socialsector@azimpremjifoundation.org and contributors
# For license information, please see license.txt

import datetime

import frappe
from frappe import _
from frappe.utils import cint, getdate, nowdate

from janadhikara.urban_mis.doctype.urban_household.urban_household import refresh_persons_count
from janadhikara.urban_mis.record import UrbanRecord, unable_marked

OLDEST = 110


def age_on(born, today=None):
	today = today or getdate(nowdate())
	return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


class UrbanPerson(UrbanRecord):
	def validate(self):
		super().validate()
		self.set_age_and_birth_date()
		self.ask_adults_only()
		self.validate_living_status()
		self.mark_respondent()
		self.warn_if_listed_twice()

	def set_age_and_birth_date(self):
		"""The date of birth gives the age. When only the age is known, the date is set to 1 January of the year of
		birth and marked approximate, to be corrected later from a document."""
		if "age" in unable_marked(self):
			self.date_of_birth = self.age = None
			self.dob_approximate = 0
			return
		dob_changed = self.date_of_birth and (self.is_new() or self.has_value_changed("date_of_birth"))
		age_changed = self.age not in (None, "") and (self.is_new() or self.has_value_changed("age"))
		if self.date_of_birth and (dob_changed or not age_changed):
			born = getdate(self.date_of_birth)
			if born > getdate(nowdate()):
				frappe.throw(_("The date of birth can't be in the future."))
			self.age = age_on(born)
			if dob_changed:
				self.dob_approximate = 0
		elif age_changed or (not self.date_of_birth and self.age not in (None, "")):
			self.date_of_birth = datetime.date(getdate(nowdate()).year - cint(self.age), 1, 1)
			self.dob_approximate = 1
		else:
			frappe.throw(_("Enter the date of birth, or the age in years if the date is not known."))
		if cint(self.age) > OLDEST:
			frappe.throw(_("The age can't be above {0}. Check the date of birth.").format(OLDEST))

	def not_asked(self):
		"""Phone and marital status are asked of adults only (an unknown age counts as not adult)."""
		hidden = set()
		if self.age in (None, "") or cint(self.age) < 18:
			hidden |= {"contact_number", "marital_status"}
		if self.no_own_phone:
			hidden.add("contact_number")
		if self.living_status != "Deceased":
			hidden.add("date_of_death")
		return hidden

	def ask_adults_only(self):
		"""Phone number and marital status are asked of adults only."""
		if self.age in (None, "") or cint(self.age) < 18:
			self.contact_number = None
			self.no_own_phone = 0
			self.marital_status = None
		elif self.no_own_phone:
			self.contact_number = None

	def mark_respondent(self):
		if not self.household:
			return
		respondent = (
			(frappe.db.get_value("Urban Household", self.household, "respondent_name") or "").strip().lower()
		)
		self.is_respondent = int(bool(respondent) and (self.member_name or "").strip().lower() == respondent)

	def warn_if_listed_twice(self):
		if not (self.settlement and self.member_name and self.date_of_birth):
			return
		twin = frappe.db.get_value(
			"Urban Person",
			{
				"settlement": self.settlement,
				"member_name": self.member_name,
				"date_of_birth": self.date_of_birth,
				"name": ["!=", self.name or ""],
			},
			"household",
		)
		if twin:
			frappe.msgprint(
				_(
					"{0} with this date of birth is already listed in this settlement (household {1}). Check that the person is not listed twice."
				).format(self.member_name, twin),
				indicator="orange",
				alert=True,
			)

	def on_update(self):
		refresh_persons_count(self.household)
		before = self.get_doc_before_save()
		if before and before.household != self.household:
			refresh_persons_count(before.household)

	def after_delete(self):
		refresh_persons_count(self.household)

	def validate_living_status(self):
		if not self.living_status:
			self.living_status = "Active"
		if self.living_status != "Deceased":
			self.date_of_death = None
