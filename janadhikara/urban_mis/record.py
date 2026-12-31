"""What every Urban MIS form shares: a hidden question keeps no answer, a question shown as mandatory is answered
unless it is marked Unable to capture, the answers are counted, the partner is filled in, and a partner works only on
its own records."""

import json

import frappe
from frappe import _
from frappe.model.document import Document

from janadhikara.security import enforce_own_partner
from janadhikara.validation import clear_hidden_answers, condition_met, require_shown_answers

OFFICE_ROLES = {"System Manager", "Program Coordinator", "Program Manager", "Organization Admin"}


def is_office_user():
	return frappe.session.user == "Administrator" or bool(OFFICE_ROLES & set(frappe.get_roles()))


UNABLE = "unable_to_capture"


def unable_questions(meta):
	"""The questions of a form that may be marked Unable to capture: the options of its hidden list field."""
	if not meta.has_field(UNABLE):
		return []
	return [q for q in (meta.get_field(UNABLE).options or "").split("\n") if q]


def unable_marked(doc):
	"""The questions marked Unable to capture on this record (only those the form allows)."""
	allowed = set(unable_questions(doc.meta))
	return {q.strip() for q in (doc.get(UNABLE) or "").split("\n") if q.strip() in allowed}


def shown_fieldnames(doc):
	"""The fields the form shows now: their own condition, and their tab's and section's, hold."""
	shown, tab_ok, section_ok = set(), True, True
	for df in doc.meta.fields:
		if df.fieldtype == "Tab Break":
			tab_ok, section_ok = condition_met(doc, df.depends_on), True
		elif df.fieldtype == "Section Break":
			section_ok = condition_met(doc, df.depends_on)
		elif tab_ok and section_ok and condition_met(doc, df.depends_on):
			shown.add(df.fieldname)
	return shown


def is_blank(value):
	return value in (None, "", []) or (isinstance(value, str) and not value.strip())


def asked_fieldnames(doc):
	"""The fields the form shows now, less those a form hides by a condition the server can't read (an age, a tick)."""
	return shown_fieldnames(doc) - doc.not_asked()


def count_answers(doc):
	"""(filled, unable, blank) over the questions the form shows."""
	marked = unable_marked(doc)
	shown = asked_fieldnames(doc)
	filled = unable = blank = 0
	for q in unable_questions(doc.meta):
		if q not in shown:
			continue
		if q in marked:
			unable += 1
		elif not is_blank(doc.get(q)):
			filled += 1
		else:
			blank += 1
	return filled, unable, blank


class UrbanRecord(Document):
	def validate(self):
		marked = unable_marked(self)
		for q in marked:  # Unable to capture holds no answer
			self.set(q, [] if self.meta.get_field(q).fieldtype == "Table MultiSelect" else None)
		clear_hidden_answers(self)
		require_shown_answers(self, skip=marked)
		self.fill_partner()
		enforce_own_partner(self)

	def not_asked(self):
		"""Questions hidden by a condition the server can't read: a form with such conditions names them here."""
		return set()

	def before_save(self):
		"""After every form's own checks, which may still change answers: tidy the Unable to capture list and count."""
		if self.meta.has_field(UNABLE):
			marked, shown = unable_marked(self), asked_fieldnames(self)
			# a question no longer asked is no longer Unable to capture either
			self.set(
				UNABLE,
				"\n".join(q for q in unable_questions(self.meta) if q in marked and q in shown) or None,
			)
		if self.meta.has_field("answers_filled"):
			self.set_answer_counts()

	def set_answer_counts(self):
		self.answers_filled, self.answers_unable, self.answers_blank = count_answers(self)

	def _get_missing_mandatory_fields(self):
		"""A mandatory question marked Unable to capture is answered."""
		marked = unable_marked(self)
		return [m for m in super()._get_missing_mandatory_fields() if m[0] not in marked]

	def fill_partner(self):
		"""Only fills what is empty: the partner of the record this one belongs to, else the signed-in worker's."""
		if not self.get("partner_organization"):
			from janadhikara.api import get_user_employee

			employee = get_user_employee()
			if employee:
				self.partner_organization = employee.parent
		if self.get("partner_organization") and not self.get("organization_name"):
			self.organization_name = frappe.db.get_value(
				"Partner Details", self.partner_organization, "organization_name"
			)


def check_staff(row, post, label, city=None, partner=None):
	"""A person picked from the staff register must hold the post, be active, and work for the partner (or in the
	city) the record belongs to. Returns the staff member's login."""
	staff = frappe.db.get_value(
		"Employee", row, ["worker_name", "post", "status", "parent", "user"], as_dict=True
	)
	if not staff:
		frappe.throw(_("{0}: pick a person from the staff register.").format(label))
	name = staff.worker_name or row
	if staff.post != post:
		frappe.throw(_("{0}: {1}'s post in the staff register is not {2}.").format(label, name, post))
	if (staff.status or "Active") != "Active":
		frappe.throw(_("{0}: {1} is no longer active in the staff register.").format(label, name))
	if partner and staff.parent != partner:
		frappe.throw(_("{0}: {1} is not on the staff of this settlement's partner.").format(label, name))
	staff_city = frappe.db.get_value("Partner Details", staff.parent, "city")
	if city and staff_city and staff_city != city:
		frappe.throw(_("{0}: {1} works in {2}, not {3}.").format(label, name, staff_city, city))
	if not staff.user:
		frappe.throw(
			_("{0}: {1} has no login yet. Add their email in the staff register first.").format(label, name)
		)
	return staff.user


def point_of(geojson):
	"""(lat, lng) of a map field: its pin, or the middle of the first shape drawn. None when nothing is on the map."""
	if not geojson:
		return None
	try:
		data = json.loads(geojson) if isinstance(geojson, str) else geojson
	except ValueError:
		return None
	features = data.get("features") if isinstance(data, dict) else None
	if features is None:
		features = [data]
	coords = []
	for feature in features:
		geometry = (feature or {}).get("geometry") or {}
		if geometry.get("type") == "Point":
			lng, lat = geometry["coordinates"][:2]
			return lat, lng
		_flatten(geometry.get("coordinates"), coords)
	if not coords:
		return None
	return (
		sum(c[1] for c in coords) / len(coords),
		sum(c[0] for c in coords) / len(coords),
	)


def _flatten(value, out):
	if isinstance(value, list | tuple) and value and isinstance(value[0], int | float):
		out.append(value)
	elif isinstance(value, list | tuple):
		for item in value:
			_flatten(item, out)


def set_point(doc, source="geo_location"):
	point = point_of(doc.get(source))
	doc.latitude, doc.longitude = (round(point[0], 6), round(point[1], 6)) if point else (None, None)
