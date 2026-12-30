"""What every Urban MIS form shares: a hidden question keeps no answer, a question shown as mandatory is answered,
only a Status the user's role may use is set, the partner is filled in, and a partner works only on its own records."""

import json

import frappe
from frappe.model.document import Document

from janadhikara.security import enforce_own_partner
from janadhikara.validation import clear_hidden_answers, require_shown_answers

OFFICE_ROLES = {"System Manager", "Program Coordinator", "Program Manager", "Organization Admin"}


def is_office_user():
	return frappe.session.user == "Administrator" or bool(OFFICE_ROLES & set(frappe.get_roles()))


class UrbanRecord(Document):
	def validate(self):
		clear_hidden_answers(self)
		require_shown_answers(self)
		if self.meta.has_field("validation_status"):
			from janadhikara.masters.doctype.validation_status.validation_status import check_status_change

			check_status_change(self)
		self.fill_partner()
		enforce_own_partner(self)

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
