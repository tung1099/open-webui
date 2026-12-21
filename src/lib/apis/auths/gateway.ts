import { completeBrowserSignIn } from '$lib/stores/session';
import { WEBUI_API_BASE_URL } from '$lib/constants';

/** Sign in with a phone number and an OTP sent by the Viettel AI gateway. The backend keeps the gateway tokens. */

const BASE = `${WEBUI_API_BASE_URL}/auths/gateway`;

export type GatewayErrorCode =
	| 'not_registered'
	| 'already_registered'
	| 'invalid'
	| 'wrong_code'
	| 'rejected'
	| 'rate_limited'
	| 'server'
	| 'network'
	| 'unknown';

export class GatewayError extends Error {
	code: GatewayErrorCode;
	constructor(code: GatewayErrorCode, message: string) {
		super(message);
		this.code = code;
	}
}

export type OtpTicket = {
	phone: string;
	/** epoch seconds: when the code stops working */
	expires_at: number;
	/** epoch seconds: when a new code may be requested */
	resend_at: number;
};

export type RegisterProfile = {
	fullName?: string;
	email?: string;
	provinceId?: string;
	departmentId?: string;
};

export type Option = { id: string; name: string };

const request = async (path: string, init: RequestInit = {}, signIn = false) => {
	let res: Response;
	try {
		res = await fetch(`${BASE}${path}`, {
			...init,
			headers: {
				'X-WebUI-Client': 'browser',
				...(init.body ? { 'Content-Type': 'application/json' } : {}),
				...init.headers
			},
			credentials: 'include'
		});
	} catch (e) {
		throw new GatewayError('network', '');
	}

	if (!res.ok) {
		const body = await res.json().catch(() => ({}));
		throw new GatewayError(
			(body.code as GatewayErrorCode) ?? 'unknown',
			typeof body.detail === 'string' ? body.detail : ''
		);
	}
	return signIn ? completeBrowserSignIn(res) : res.json();
};

const post = (path: string, body: object, signIn = false) =>
	request(path, { method: 'POST', body: JSON.stringify(body) }, signIn);

/** 0912 345 678, 912345678, +84912345678 and 84912345678 all become 0912345678. Null when it is not a Vietnamese mobile. */
export const normalizePhone = (raw: string): string | null => {
	let phone = raw.replace(/[\s.\-()]/g, '');
	if (phone.startsWith('+84')) phone = '0' + phone.slice(3);
	else if (phone.startsWith('84') && phone.length === 11) phone = '0' + phone.slice(2);
	// Typed after the +84 shown in the field, so without the leading zero.
	else if (/^[35789]\d{8}$/.test(phone)) phone = '0' + phone;
	return /^0[35789]\d{8}$/.test(phone) ? phone : null;
};

export const sendOtp = (phone: string): Promise<OtpTicket> => post('/phone/send-otp', { phone });

export const verifyOtp = (phone: string, otp: string) =>
	post('/phone/verify-otp', { phone, otp }, true);

export const getProvinces = (): Promise<Option[]> => request('/register/provinces');

export const getDepartments = (provinceId: string): Promise<Option[]> =>
	request(`/register/departments?provinceId=${encodeURIComponent(provinceId)}`);

export const registerSendOtp = (phone: string, profile: RegisterProfile): Promise<OtpTicket> =>
	post('/register/send-otp', { phone, ...profile });

export const registerVerifyOtp = (phone: string, otp: string, profile: RegisterProfile) =>
	post('/register/verify-otp', { phone, otp, ...profile }, true);
