"""Who works where in Urban MIS: the checks on a partner's Programme Manager and a cluster's people, and the staff
register, a read-only list of everyone on the partners' staff with what they are assigned to.

The staff themselves stay where they are kept for every city, as rows of their partner's record (Employee). The
register is rebuilt from those rows and the assignments whenever either changes, so it never needs editing."""

import frappe
from frappe import _

from janadhikara.urban_mis.record import check_staff

REGISTER = "Urban Staff Register"


# --- checks (doc_events on Partner Details and Cluster) ------------------------------------------------------------
def check_partner(doc, method=None):
	"""A partner's Programme Manager holds that post; a specialist partner has no Programme Manager of its own here."""
	if doc.get("programme_manager_staff"):
		doc.programme_manager = check_staff(
			doc.programme_manager_staff, "Programme Manager", _("Programme Manager")
		)
	elif doc.meta.has_field("programme_manager"):
		doc.programme_manager = None


def check_cluster(doc, method=None):
	if doc.get("mis_coordinator_staff"):
		doc.mis_coordinator = check_staff(
			doc.mis_coordinator_staff, "MIS Coordinator", _("MIS Coordinator"), city=doc.get("city")
		)
	elif doc.meta.has_field("mis_coordinator"):
		doc.mis_coordinator = None
	if doc.get("default_ac_staff"):
		check_staff(
			doc.default_ac_staff, "Area Coordinator", _("Default Area Coordinator"), city=doc.get("city")
		)
	seen = set()
	for row in doc.get("specialist_partners") or []:
		if row.partner in seen:
			frappe.throw(_("{0} is listed twice.").format(row.partner))
		seen.add(row.partner)
		kind, city, name = frappe.db.get_value(
			"Partner Details", row.partner, ["partner_type", "city", "organization_name"]
		) or (None, None, row.partner)
		if kind != "Specialist partner":
			frappe.throw(_("{0} is not a specialist partner (Type of partner).").format(name))
		if doc.get("city") and city and city != doc.city:
			frappe.throw(_("{0} works in {1}, not {2}.").format(name, city, doc.city))


# --- the staff register ------------------------------------------------------------------------------------------
def rebuild_staff_register(doc=None, method=None):
	"""Make the register match the staff rows and their assignments. Used as a doc_event and after migrate."""
	if not frappe.db.table_exists(REGISTER) or not frappe.db.table_exists("Urban Settlement"):
		return
	staff = frappe.get_all(
		"Employee",
		filters={"parenttype": "Partner Details"},
		fields=["name", "worker_name", "post", "status", "user", "mobile_number", "parent"],
	)
	partners = {
		p.name: p
		for p in frappe.get_all(
			"Partner Details",
			fields=["name", "organization_name", "partner_type", "city", "programme_manager_staff"],
		)
	}
	assigned = {row.name: [] for row in staff}
	settlements = {row.name: 0 for row in staff}
	streets = {row.name: 0 for row in staff}

	def add(row, text):
		if row in assigned:
			assigned[row].append(text)

	for p in partners.values():
		if p.programme_manager_staff:
			add(p.programme_manager_staff, _("Programme Manager: {0}").format(p.organization_name or p.name))
	for c in frappe.get_all("Cluster", fields=["name", "mis_coordinator_staff", "default_ac_staff"]):
		if c.mis_coordinator_staff:
			add(c.mis_coordinator_staff, _("MIS Coordinator: cluster {0}").format(c.name))
		if c.default_ac_staff:
			add(c.default_ac_staff, _("Default AC: cluster {0}").format(c.name))
	by_ac = {}
	for s in frappe.get_all(
		"Urban Settlement",
		filters={"area_coordinator_staff": ["is", "set"]},
		fields=["area_coordinator_staff", "settlement_name"],
		order_by="settlement_name",
	):
		by_ac.setdefault(s.area_coordinator_staff, []).append(s.settlement_name)
	for row, names in by_ac.items():
		if row in settlements:
			settlements[row] = len(names)
		add(row, _("AC: {0}").format(", ".join(names)))
	by_co = {}
	for s in frappe.get_all(
		"Urban Street",
		filters={"community_organiser_staff": ["is", "set"]},
		fields=["community_organiser_staff", "street_name", "settlement"],
		order_by="street_order",
	):
		by_co.setdefault(s.community_organiser_staff, []).append(s)
	settlement_names = dict(
		frappe.get_all("Urban Settlement", fields=["name", "settlement_name"], as_list=True)
	)
	for row, rows in by_co.items():
		if row in streets:
			streets[row] = len(rows)
		per_settlement = {}
		for s in rows:
			per_settlement.setdefault(settlement_names.get(s.settlement, s.settlement), []).append(
				s.street_name
			)
		add(
			row,
			_("CO: {0}").format(
				"; ".join(f"{name} ({', '.join(names)})" for name, names in per_settlement.items())
			),
		)

	existing = {r.name: r for r in frappe.get_all(REGISTER, fields=["*"])}
	for row in staff:
		partner = partners.get(row.parent) or frappe._dict()
		values = {
			"worker_name": row.worker_name or row.user or row.name,
			"post": row.post,
			"status": row.status or "Active",
			"login": row.user,
			"mobile_number": row.mobile_number,
			"partner_organization": row.parent,
			"organization_name": partner.organization_name,
			"partner_type": partner.partner_type,
			"city": partner.city,
			"assigned_to": "\n".join(assigned[row.name]) or None,
			"settlements_count": settlements[row.name],
			"streets_count": streets[row.name],
		}
		old = existing.pop(row.name, None)
		if old is None:
			frappe.get_doc({"doctype": REGISTER, "staff": row.name, **values}).db_insert()
		elif any((old.get(k) or None) != (v or None) for k, v in values.items()):
			frappe.db.set_value(REGISTER, row.name, values, update_modified=True)
	for gone in existing:
		frappe.db.delete(REGISTER, {"name": gone})


def rebuild_after_migrate():
	rebuild_staff_register()
