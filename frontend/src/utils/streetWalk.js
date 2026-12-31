// Recording a line by walking it (Urban MIS streets): the phone's location is read while the person walks, poor or
// impossible readings are dropped, and the kept points are thinned into a line when they stop.

const MAX_ACCURACY = 25; // metres: a reading less sure than this is not used ("GPS weak")
const MIN_STEP = 4; // metres: closer than this to the last kept point adds nothing
const MAX_SPEED = 7; // metres a second: a faster jump is the GPS wandering, not a person walking
const SIMPLIFY = 2; // metres: zigzags smaller than this are smoothed out

const R = 6371000;
const rad = (d) => (d * Math.PI) / 180;

// Metres between two [lat, lng] points.
export function distance(a, b) {
	const dLat = rad(b[0] - a[0]);
	const dLng = rad(b[1] - a[1]);
	const h =
		Math.sin(dLat / 2) ** 2 +
		Math.cos(rad(a[0])) * Math.cos(rad(b[0])) * Math.sin(dLng / 2) ** 2;
	return 2 * R * Math.asin(Math.sqrt(h));
}

// Douglas-Peucker on a flat projection around the first point (fine for a street's few hundred metres).
export function simplify(points, tolerance = SIMPLIFY) {
	if (points.length < 3) return points.slice();
	const [lat0] = points[0];
	const xy = points.map(([lat, lng]) => [rad(lng) * R * Math.cos(rad(lat0)), rad(lat) * R]);
	const keep = new Array(points.length).fill(false);
	keep[0] = keep[points.length - 1] = true;
	const stack = [[0, points.length - 1]];
	while (stack.length) {
		const [first, last] = stack.pop();
		const [x1, y1] = xy[first];
		const [x2, y2] = xy[last];
		const len = Math.hypot(x2 - x1, y2 - y1) || 1;
		let worst = -1;
		let worstAt = -1;
		for (let i = first + 1; i < last; i++) {
			const [x, y] = xy[i];
			const d = Math.abs((y2 - y1) * x - (x2 - x1) * y + x2 * y1 - y2 * x1) / len;
			if (d > worst) {
				worst = d;
				worstAt = i;
			}
		}
		if (worst > tolerance) {
			keep[worstAt] = true;
			stack.push([first, worstAt], [worstAt, last]);
		}
	}
	return points.filter((_, i) => keep[i]);
}

// One walk. onPoint([lat, lng]) for each kept point, onStatus(text, kind) for what to show under the map
// (kind: "ok" | "weak" | "error"). stop() returns the thinned line, [] when too little was recorded.
export function createWalk({ onPoint, onStatus }) {
	const points = [];
	let last = null; // { point, time }
	let watchId = null;
	let wakeLock = null;

	async function keepAwake() {
		try {
			wakeLock = await navigator.wakeLock?.request("screen");
		} catch {
			wakeLock = null; // not offered (older phones): the person keeps the screen on themselves
		}
	}
	function onVisible() {
		if (document.visibilityState === "visible" && watchId !== null) keepAwake();
	}

	function onPosition(position) {
		const { latitude, longitude, accuracy } = position.coords;
		const point = [latitude, longitude];
		if (accuracy > MAX_ACCURACY) {
			onStatus(
				`GPS weak (about ${Math.round(
					accuracy
				)} m). Wait a moment, or step away from tall walls.`,
				"weak"
			);
			return;
		}
		if (last) {
			const metres = distance(last.point, point);
			const seconds = Math.max((position.timestamp - last.time) / 1000, 0.001);
			if (metres < MIN_STEP) return;
			if (metres / seconds > MAX_SPEED) return;
		}
		last = { point, time: position.timestamp };
		points.push(point);
		onPoint(point);
		onStatus(
			`Recording: ${points.length} point${
				points.length === 1 ? "" : "s"
			}, GPS within about ${Math.round(accuracy)} m.`,
			"ok"
		);
	}

	function onError(err) {
		if (err?.code === 1)
			onStatus(
				"Location is blocked for this site. Allow location in the browser and in the phone settings, then start again.",
				"error"
			);
		else onStatus("Waiting for the GPS. Keep the screen on and stay outdoors.", "weak");
	}

	return {
		points,
		start() {
			if (!navigator.geolocation) {
				onStatus("This browser can't give the location.", "error");
				return false;
			}
			if (window.isSecureContext === false) {
				onStatus("Walking needs the app opened over a secure (https) address.", "error");
				return false;
			}
			onStatus("Waiting for the GPS...", "weak");
			watchId = navigator.geolocation.watchPosition(onPosition, onError, {
				enableHighAccuracy: true,
				maximumAge: 0,
				timeout: 20000,
			});
			keepAwake();
			document.addEventListener("visibilitychange", onVisible);
			return true;
		},
		stop() {
			if (watchId !== null) navigator.geolocation.clearWatch(watchId);
			watchId = null;
			document.removeEventListener("visibilitychange", onVisible);
			wakeLock?.release?.().catch(() => {});
			wakeLock = null;
			return points.length >= 2 ? simplify(points) : [];
		},
	};
}
