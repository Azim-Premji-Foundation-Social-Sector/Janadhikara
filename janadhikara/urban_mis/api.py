"""What the Urban MIS maps show around the line or shape being drawn."""

import frappe


@frappe.whitelist()
def street_map(settlement: str, street: str | None = None):
	"""A settlement's boundary, its pin, and the lines of its streets (except `street`, the one being drawn), for the
	street and settlement maps. Only for someone who may read the settlement."""
	if not settlement or not frappe.db.exists("Urban Settlement", settlement):
		return None
	doc = frappe.get_doc("Urban Settlement", settlement)
	doc.check_permission("read")
	streets = frappe.get_all(
		"Urban Street",
		filters={"settlement": settlement, "name": ["!=", street or ""], "street_line": ["is", "set"]},
		fields=["name", "street_name", "street_order", "street_line"],
		order_by="street_order asc",
	)
	return {
		"boundary": doc.boundary,
		"centre": [doc.latitude, doc.longitude] if doc.latitude and doc.longitude else None,
		"streets": [
			{
				"name": s.name,
				"label": f"{s.street_order or ''} {s.street_name or ''}".strip(),
				"line": s.street_line,
			}
			for s in streets
		],
	}
