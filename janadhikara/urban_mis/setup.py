"""after_migrate: the Urban MIS Home card, a starting list of land owners and the site's own city, each made once
per site.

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
	("City", "Cities", "city"),
	("Cluster", "Clusters", "cluster"),
	("Partner Details", "Partners", "partner-details"),
	("Partner Type", "Type of partner", "partner-type"),
	("Urban Staff Register", "Staff register", "urban-staff-register"),
]
# Who a partner is in the programme (Partner Details > Type of partner). Settlements take Implementing partners only.
PARTNER_TYPES = [
	("Implementing partner", "Does all the work on the ground: listing and the modules in its settlements."),
	(
		"Technical partner",
		"Capacity building and module development only. Does not work in the settlements itself.",
	),
	(
		"Specialist partner",
		"Gives a specific service (for example disability) in clusters where an implementing partner already works. Listed on those clusters; can see the listing there, not change it.",
	),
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
DESCRIPTION = "Line listing: settlements, streets, households and people, and who works where."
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
	if "consent_parked_v2" not in done and frappe.db.exists("App Module Group", GROUP):
		group = frappe.get_doc("App Module Group", GROUP)
		kept = [item for item in group.items if item.doctype_name not in PARKED]
		if len(kept) != len(group.items):
			group.items = kept
		group.description = DESCRIPTION
		group.save(ignore_permissions=True)
		done.add("consent_parked_v2")
	if "city_master" not in done and frappe.db.table_exists("City"):
		_make_site_city()
		_add_to_card("City")
		done.add("city_master")
	if "who_works_where" not in done and frappe.db.table_exists("Partner Type"):
		for name, description in PARTNER_TYPES:
			if not frappe.db.exists("Partner Type", name):
				frappe.get_doc(
					{
						"doctype": "Partner Type",
						"partner_type_name": name,
						"description": description,
						"enabled": 1,
					}
				).insert(ignore_permissions=True)
		for doctype in ("Cluster", "Partner Details", "Partner Type", "Urban Staff Register"):
			_add_to_card(doctype)
		done.add("who_works_where")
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
			"description": DESCRIPTION,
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


def _make_site_city():
	"""The site's own city (App Setting > City Name) as the first City record, so clusters can pick it."""
	from janadhikara.city_directory import get_city

	name = (
		frappe.db.get_single_value("App Setting", "city_name")
		if frappe.db.exists("DocType", "App Setting")
		else None
	)
	if name and not frappe.db.exists("City", name):
		frappe.get_doc(
			{"doctype": "City", "city_name": name, "state": (get_city(name) or {}).get("state"), "enabled": 1}
		).insert(ignore_permissions=True)


def _add_to_card(doctype):
	"""Add one of ITEMS to a card made before it was in the list."""
	if not frappe.db.exists("App Module Group", GROUP):
		return
	from janadhikara.menu import ITEM_ICONS

	group = frappe.get_doc("App Module Group", GROUP)
	if any(item.doctype_name == doctype for item in group.items):
		return
	_doctype, label, route = next(item for item in ITEMS if item[0] == doctype)
	group.append(
		"items",
		{
			"item_type": "DocType",
			"doctype_name": doctype,
			"label": label,
			"route": route,
			"icon": ITEM_ICONS.get(doctype),
		},
	)
	group.save(ignore_permissions=True)
