// Urban Person: the age follows the date of birth (the server sets an approximate date when only the age is typed),
// and the household's first person record starts as the respondent, so the name and phone are not typed twice.
import { call } from "frappe-ui";

function ageFromDob(dob) {
	const born = new Date(dob);
	if (!dob || Number.isNaN(born.getTime())) return null;
	const now = new Date();
	let age = now.getFullYear() - born.getFullYear();
	if (
		now.getMonth() < born.getMonth() ||
		(now.getMonth() === born.getMonth() && now.getDate() < born.getDate())
	)
		age -= 1;
	return Math.max(0, age);
}

async function startAsRespondent(values) {
	if (!values.household || values.member_name || values.name) return;
	try {
		const count = await call("frappe.client.get_count", {
			doctype: "Urban Person",
			filters: { household: values.household },
		});
		if ((count?.message ?? count) > 0) return;
		const res = await call("frappe.client.get_value", {
			doctype: "Urban Household",
			filters: values.household,
			fieldname: ["respondent_name", "phone_number", "no_phone"],
		});
		const hh = res?.message ?? res;
		if (!hh || values.member_name) return;
		values.member_name = hh.respondent_name || "";
		if (hh.no_phone) values.no_own_phone = 1;
		else if (hh.phone_number) values.contact_number = hh.phone_number;
	} catch {
		// offline: the name is typed
	}
}

export function onLoad(values) {
	if (values.date_of_birth && !values.dob_approximate)
		values.age = ageFromDob(values.date_of_birth);
	startAsRespondent(values);
}

export function onFieldChange(fieldname, values) {
	if (fieldname === "date_of_birth") {
		values.age = ageFromDob(values.date_of_birth);
		values.dob_approximate = 0;
	}
	if (fieldname === "household") startAsRespondent(values);
}
