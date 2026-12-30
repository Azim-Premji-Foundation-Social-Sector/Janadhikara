"""after_migrate: the Urban MIS Home card and a starting list of land owners, each made once per site.

The card is created switched off: a site turns it on (App Module Group "Urban MIS" > Enabled) when it wants to try
the forms, and can limit it to some roles there. Once made, the card and the list belong to the site's admins: a
card or a land owner they change or delete is never put back."""

import frappe

GROUP = "Urban MIS"
DONE_KEY = "janadhikara_urban_mis_setup"
ITEMS = [
	("Urban Settlement", "Settlement", "urban-settlement"),
	("Urban Street", "Street", "urban-street"),
	("Urban Household", "Household", "urban-household"),
	("Urban Person", "Person", "urban-person"),
	("Urban Land Owner", "Land Owners", "urban-land-owner"),
]
# A sample to start from: each city replaces it with its own departments and boards.
LAND_OWNERS = [
	"Private",
	"Municipal Corporation",
	"Slum or Housing Board",
	"Revenue Department",
	"Railways",
	"Defence / Cantonment",
	"Any other",
	"Not known",
]
# Consent is parked until the consent arrangement moves (Mathew, 30 Dec 2026): the record stays, off the card.
PARKED = ("Urban Consent",)


def ensure_urban_mis():
	done = set(frappe.parse_json(frappe.db.get_default(DONE_KEY) or "[]"))
	if "group" not in done and frappe.db.table_exists("App Module Group"):
		_make_group()
		done.add("group")
	if "land_owners" not in done and frappe.db.table_exists("Urban Land Owner"):
		for name in LAND_OWNERS:
			if not frappe.db.exists("Urban Land Owner", name):
				frappe.get_doc({"doctype": "Urban Land Owner", "owner_name": name, "enabled": 1}).insert(
					ignore_permissions=True
				)
		done.add("land_owners")
	if "land_owner_not_known" not in done and frappe.db.table_exists("Urban Land Owner"):
		# so that a guess is not recorded; added once to sites that got the list before it
		if not frappe.db.exists("Urban Land Owner", "Not known"):
			frappe.get_doc({"doctype": "Urban Land Owner", "owner_name": "Not known", "enabled": 1}).insert(
				ignore_permissions=True
			)
		done.add("land_owner_not_known")
	if "consent_parked" not in done and frappe.db.exists("App Module Group", GROUP):
		group = frappe.get_doc("App Module Group", GROUP)
		kept = [item for item in group.items if item.doctype_name not in PARKED]
		if len(kept) != len(group.items):
			group.items = kept
			group.save(ignore_permissions=True)
		done.add("consent_parked")
	frappe.db.set_default(DONE_KEY, frappe.as_json(sorted(done)))


def _make_group():
	from janadhikara.menu import ITEM_ICONS

	if frappe.db.exists("App Module Group", GROUP):
		return
	last = (
		frappe.db.sql(
			"select max(sort_order) from `tabApp Module Group` where group_name != 'Help & Support'"
		)[0][0]
		or 3
	)
	frappe.get_doc(
		{
			"doctype": "App Module Group",
			"group_name": GROUP,
			"enabled": 0,
			"icon": "list-ordered",
			"color": "Purple",
			"use_sidebar": 0,
			"description": "Line listing: settlements, streets, households and people.",
			"sort_order": last + 1,
			"items": [
				{
					"item_type": "DocType",
					"doctype_name": doctype,
					"label": label,
					"route": route,
					"icon": ITEM_ICONS.get(doctype),
				}
				for doctype, label, route in ITEMS
				if frappe.db.exists("DocType", doctype)
			],
		}
	).insert(ignore_permissions=True)
	if frappe.db.exists("App Module Group", "Help & Support"):
		frappe.db.set_value(
			"App Module Group", "Help & Support", "sort_order", last + 2, update_modified=False
		)
