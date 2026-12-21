<script lang="ts">
	import { getContext, onDestroy, onMount, tick } from 'svelte';

	import {
		GatewayError,
		getDepartments,
		getProvinces,
		normalizePhone,
		registerSendOtp,
		registerVerifyOtp,
		sendOtp,
		verifyOtp,
		type Option,
		type OtpTicket,
		type RegisterProfile
	} from '$lib/apis/auths/gateway';
	import Spinner from '$lib/components/common/Spinner.svelte';

	const i18n = getContext('i18n');

	/** Called with the signed-in session once the gateway accepted the code. */
	export let onSession: (session: any) => Promise<void> | void;

	const CODE_LENGTH = 6;

	type Step = 'phone' | 'otp' | 'register';

	let step: Step = 'phone';
	// The code being entered belongs to a new account rather than an existing one.
	let signingUp = false;

	let phoneInput = '';
	let phone = ''; // normalised: 0912345678
	let digits: string[] = Array(CODE_LENGTH).fill('');
	let boxes: HTMLInputElement[] = [];
	let ticket: OtpTicket | null = null;

	let fullName = '';
	let email = '';
	let provinceId = '';
	let departmentId = '';
	let consent = false;
	let provinces: Option[] = [];
	let departments: Option[] = [];
	let loadingProvinces = false;
	let loadingDepartments = false;

	let busy = false;
	let error = '';
	let codeError = false;

	let now = Math.floor(Date.now() / 1000);
	let timer: ReturnType<typeof setInterval>;

	onMount(() => {
		timer = setInterval(() => (now = Math.floor(Date.now() / 1000)), 1000);
	});
	onDestroy(() => clearInterval(timer));

	$: code = digits.join('');
	$: secondsToExpire = ticket ? Math.max(0, ticket.expires_at - now) : 0;
	$: secondsToResend = ticket ? Math.max(0, ticket.resend_at - now) : 0;
	$: expired = step === 'otp' && !!ticket && secondsToExpire === 0;
	$: maskedPhone = phone ? `${phone.slice(0, 4)} ${phone.slice(4, 7)} ${phone.slice(7)}` : '';

	const clock = (seconds: number) =>
		`${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;

	const messageOf = (e: unknown): string => {
		if (e instanceof GatewayError) {
			if (e.message) return e.message;
			switch (e.code) {
				case 'network':
					return $i18n.t('Cannot reach the server. Please check your connection and try again.');
				case 'rate_limited':
					return $i18n.t('Too many attempts. Please wait a few minutes and try again.');
				case 'wrong_code':
					return $i18n.t('The code is wrong or has expired.');
				case 'server':
					return $i18n.t('The server ran into a problem. Please try again later.');
			}
		}
		return $i18n.t('Something went wrong. Please try again.');
	};

	// The boxes are disabled while a request runs, so focus waits until it is over.
	let wantFocus = false;
	$: if (wantFocus && step === 'otp' && !busy && !expired) {
		wantFocus = false;
		tick().then(() => boxes[0]?.focus());
	}

	const resetCode = () => {
		digits = Array(CODE_LENGTH).fill('');
		wantFocus = true;
	};

	const enterCodeStep = async (next: OtpTicket, asSignUp: boolean) => {
		ticket = next;
		now = Math.floor(Date.now() / 1000);
		signingUp = asSignUp;
		step = 'otp';
		error = '';
		codeError = false;
		resetCode();
	};

	const back = () => {
		error = '';
		codeError = false;
		if (step === 'otp' && signingUp) {
			step = 'register';
		} else {
			step = 'phone';
			signingUp = false;
		}
	};

	const profile = (): RegisterProfile => ({
		...(fullName.trim() && { fullName: fullName.trim() }),
		...(email.trim() && { email: email.trim() }),
		// The gateway wants a province and a department together or neither.
		...(provinceId && departmentId && { provinceId, departmentId })
	});

	// ── Phone ────────────────────────────────────────────────────────────────

	const submitPhone = async () => {
		if (busy) return;
		const normalized = normalizePhone(phoneInput);
		if (!normalized) {
			error = $i18n.t('Enter a valid mobile number, for example 0912345678.');
			return;
		}
		phone = normalized;
		busy = true;
		error = '';
		try {
			await enterCodeStep(await sendOtp(phone), false);
		} catch (e) {
			if (e instanceof GatewayError && e.code === 'not_registered') {
				await startSignUp();
			} else {
				error = messageOf(e);
			}
		} finally {
			busy = false;
		}
	};

	// ── Sign-up ──────────────────────────────────────────────────────────────

	const startSignUp = async () => {
		step = 'register';
		error = '';
		if (provinces.length === 0) {
			loadingProvinces = true;
			try {
				provinces = await getProvinces();
			} catch (e) {
				// The profile is optional, so the form still works without the list.
				provinces = [];
			} finally {
				loadingProvinces = false;
			}
		}
	};

	const pickProvince = async () => {
		departmentId = '';
		departments = [];
		if (!provinceId) return;
		loadingDepartments = true;
		const wanted = provinceId;
		try {
			const list = await getDepartments(wanted);
			if (wanted === provinceId) departments = list;
		} catch (e) {
			departments = [];
		} finally {
			loadingDepartments = false;
		}
	};

	const submitRegister = async () => {
		if (busy) return;
		if (!consent) {
			error = $i18n.t('Please agree to the terms to create an account.');
			return;
		}
		busy = true;
		error = '';
		try {
			await enterCodeStep(await registerSendOtp(phone, profile()), true);
		} catch (e) {
			if (e instanceof GatewayError && e.code === 'already_registered') {
				// The number has an account after all: sign in with it.
				error = messageOf(e);
				step = 'phone';
			} else {
				error = messageOf(e);
			}
		} finally {
			busy = false;
		}
	};

	// ── Code ─────────────────────────────────────────────────────────────────

	const resend = async () => {
		if (busy || secondsToResend > 0) return;
		busy = true;
		error = '';
		try {
			await enterCodeStep(
				signingUp ? await registerSendOtp(phone, profile()) : await sendOtp(phone),
				signingUp
			);
		} catch (e) {
			error = messageOf(e);
		} finally {
			busy = false;
		}
	};

	const submitCode = async () => {
		if (busy || expired) return;
		// Read the boxes now: `code` is only recomputed after the current update.
		const entered = digits.join('');
		if (entered.length !== CODE_LENGTH) {
			error = $i18n.t('Enter all {{count}} digits of the code.', { count: CODE_LENGTH });
			codeError = true;
			return;
		}
		busy = true;
		error = '';
		codeError = false;
		try {
			const session = signingUp
				? await registerVerifyOtp(phone, entered, profile())
				: await verifyOtp(phone, entered);
			await onSession(session);
		} catch (e) {
			error = messageOf(e);
			if (e instanceof GatewayError && (e.code === 'wrong_code' || e.code === 'invalid')) {
				codeError = true;
				resetCode();
			}
		} finally {
			busy = false;
		}
	};

	const spread = (index: number, text: string) => {
		const typed = text.replace(/\D/g, '').slice(0, CODE_LENGTH - index);
		if (!typed) return;
		typed.split('').forEach((digit, offset) => (digits[index + offset] = digit));
		digits = digits;
		codeError = false;
		boxes[Math.min(index + typed.length, CODE_LENGTH - 1)]?.focus();
		if (digits.every(Boolean)) submitCode();
	};

	const onBoxInput = (index: number, e: Event) => {
		const input = e.target as HTMLInputElement;
		const value = input.value.replace(/\D/g, '');
		// A pasted code, or the one the phone offers to fill in from the SMS, arrives as one value.
		if (value.length > 1) {
			input.value = digits[index];
			spread(index, value);
			return;
		}
		digits[index] = value;
		input.value = value;
		digits = digits;
		codeError = false;
		if (value && index < CODE_LENGTH - 1) boxes[index + 1]?.focus();
		if (digits.every(Boolean)) submitCode();
	};

	const onBoxKeydown = (index: number, e: KeyboardEvent) => {
		if (e.key === 'Backspace' && !digits[index] && index > 0) {
			digits[index - 1] = '';
			digits = digits;
			boxes[index - 1]?.focus();
			e.preventDefault();
		} else if (e.key === 'ArrowLeft' && index > 0) {
			boxes[index - 1]?.focus();
			e.preventDefault();
		} else if (e.key === 'ArrowRight' && index < CODE_LENGTH - 1) {
			boxes[index + 1]?.focus();
			e.preventDefault();
		}
	};

	const onBoxPaste = (index: number, e: ClipboardEvent) => {
		e.preventDefault();
		spread(index, e.clipboardData?.getData('text') ?? '');
	};

	const field =
		'h-9 w-full rounded-lg border border-base-100/50 bg-base-50/40 px-3 text-sm text-base-800 outline-hidden transition-colors placeholder:text-base-300 focus:border-blue-400 disabled:opacity-50 dark:border-base-0/[0.06] dark:bg-base-0/[0.03] dark:text-base-200 dark:placeholder:text-base-700 dark:focus:border-blue-500';
	const label = 'mb-1 block text-xs font-medium text-base-800 dark:text-base-200';
	const primary =
		'flex h-9 w-full items-center justify-center gap-2 rounded-lg bg-base-900 px-3 text-sm font-medium text-base-0 transition hover:bg-base-1000 aria-disabled:opacity-60 dark:bg-base-100 dark:text-base-900 dark:hover:bg-base-0';
	const textButton =
		'text-xs text-base-600 transition-colors hover:text-base-900 disabled:cursor-not-allowed disabled:opacity-60 dark:text-base-400 dark:hover:text-base-0';
</script>

<div class="flex flex-col" data-step={step}>
	{#if step !== 'phone'}
		<button
			type="button"
			class="-ms-1 mb-3 flex w-fit items-center gap-1 {textButton}"
			on:click={back}
			disabled={busy}
		>
			<svg
				xmlns="http://www.w3.org/2000/svg"
				viewBox="0 0 20 20"
				fill="currentColor"
				class="size-3.5"
				aria-hidden="true"
			>
				<path
					fill-rule="evenodd"
					d="M12.79 5.23a.75.75 0 0 1-.02 1.06L8.83 10l3.94 3.71a.75.75 0 1 1-1.04 1.08l-4.5-4.25a.75.75 0 0 1 0-1.08l4.5-4.25a.75.75 0 0 1 1.06.02Z"
					clip-rule="evenodd"
				/>
			</svg>
			{signingUp && step === 'otp' ? $i18n.t('Edit details') : $i18n.t('Use a different number')}
		</button>
	{/if}

	<!-- Step 1: phone number -->
	{#if step === 'phone'}
		<form class="flex flex-col" on:submit|preventDefault={submitPhone} novalidate>
			<h2 class="text-base font-medium tracking-tight">
				{$i18n.t('Sign in with your phone number')}
			</h2>
			<p class="mt-1 text-xs text-base-600 dark:text-base-400">
				{$i18n.t("We'll text you a 6-digit code to confirm it's you.")}
			</p>

			<div class="mt-5">
				<label for="gateway-phone" class={label}>{$i18n.t('Phone number')}</label>
				<div class="relative">
					<span
						class="pointer-events-none absolute inset-y-0 start-3 flex items-center text-sm text-base-500"
						aria-hidden="true">+84</span
					>
					<input
						id="gateway-phone"
						bind:value={phoneInput}
						type="tel"
						inputmode="tel"
						autocomplete="tel-national"
						name="phone"
						class="{field} ps-11"
						placeholder="912 345 678"
						required
						disabled={busy}
						on:input={() => (error = '')}
					/>
				</div>
			</div>

			{#if error}
				<p role="alert" class="mt-2 text-xs text-red-600 dark:text-red-400">{error}</p>
			{/if}

			<button class="mt-4 {primary}" type="submit" aria-disabled={busy || !phoneInput.trim()}>
				{$i18n.t('Get code')}
				{#if busy}<Spinner className="size-3.5" />{/if}
			</button>
		</form>

		<!-- Step 2: the code -->
	{:else if step === 'otp'}
		<form class="flex flex-col" on:submit|preventDefault={submitCode} novalidate>
			<h2 class="text-base font-medium tracking-tight">
				{$i18n.t('Enter the code')}
			</h2>
			<p class="mt-1 text-xs text-base-600 dark:text-base-400">
				{$i18n.t('We sent a 6-digit code to {{phone}}.', { phone: maskedPhone })}
			</p>

			<div class="mt-5 flex justify-between gap-1.5" role="group" aria-label={$i18n.t('Code')}>
				{#each digits as digit, index}
					<input
						bind:this={boxes[index]}
						value={digit}
						type="text"
						inputmode="numeric"
						pattern="[0-9]*"
						maxlength={index === 0 ? CODE_LENGTH : 1}
						autocomplete={index === 0 ? 'one-time-code' : 'off'}
						aria-label={$i18n.t('Digit {{n}}', { n: index + 1 })}
						aria-invalid={codeError}
						disabled={busy || expired}
						class="size-10 min-w-0 flex-1 rounded-lg border bg-base-50/40 text-center text-lg font-medium text-base-900 outline-hidden transition-colors focus:border-blue-400 disabled:opacity-50 dark:bg-base-0/[0.03] dark:text-base-100 dark:focus:border-blue-500 {codeError
							? 'border-red-400 dark:border-red-500'
							: 'border-base-100/50 dark:border-base-0/[0.06]'}"
						on:input={(e) => onBoxInput(index, e)}
						on:keydown={(e) => onBoxKeydown(index, e)}
						on:paste={(e) => onBoxPaste(index, e)}
						on:focus={(e) => e.currentTarget.select()}
					/>
				{/each}
			</div>

			<div class="mt-2 min-h-4 text-xs" aria-live="polite">
				{#if error}
					<p role="alert" class="text-red-600 dark:text-red-400">{error}</p>
				{:else if expired}
					<p class="text-amber-600 dark:text-amber-400">
						{$i18n.t('The code has expired. Request a new one.')}
					</p>
				{:else}
					<p class="text-base-500 dark:text-base-500">
						{$i18n.t('The code expires in {{time}}.', { time: clock(secondsToExpire) })}
					</p>
				{/if}
			</div>

			<button
				class="mt-4 {primary}"
				type="submit"
				aria-disabled={busy || expired || code.length !== CODE_LENGTH}
			>
				{signingUp ? $i18n.t('Create account') : $i18n.t('Sign in')}
				{#if busy}<Spinner className="size-3.5" />{/if}
			</button>

			<div class="mt-3 text-center">
				<button
					type="button"
					class={textButton}
					on:click={resend}
					disabled={busy || secondsToResend > 0}
				>
					{secondsToResend > 0
						? $i18n.t('Resend code in {{seconds}}s', { seconds: secondsToResend })
						: $i18n.t('Resend code')}
				</button>
			</div>
		</form>

		<!-- Sign-up: the number has no account yet -->
	{:else}
		<form class="flex flex-col" on:submit|preventDefault={submitRegister} novalidate>
			<h2 class="text-base font-medium tracking-tight">
				{$i18n.t('Create your account')}
			</h2>
			<p class="mt-1 text-xs text-base-600 dark:text-base-400">
				{$i18n.t('{{phone}} has no account yet. Everything below is optional except agreeing.', {
					phone: maskedPhone
				})}
			</p>

			<div class="mt-5 flex flex-col gap-3">
				<div>
					<label for="gateway-name" class={label}>{$i18n.t('Full name')}</label>
					<input
						id="gateway-name"
						bind:value={fullName}
						type="text"
						maxlength="100"
						autocomplete="name"
						class={field}
						placeholder={$i18n.t('Enter Your Full Name')}
						disabled={busy}
					/>
				</div>

				<div>
					<label for="gateway-email" class={label}>{$i18n.t('Email')}</label>
					<input
						id="gateway-email"
						bind:value={email}
						type="email"
						maxlength="200"
						autocomplete="email"
						autocapitalize="off"
						spellcheck="false"
						class={field}
						placeholder={$i18n.t('Enter Your Email')}
						disabled={busy}
					/>
				</div>

				<div>
					<label for="gateway-province" class={label}>{$i18n.t('Province / City')}</label>
					<select
						id="gateway-province"
						bind:value={provinceId}
						on:change={pickProvince}
						class={field}
						disabled={busy || loadingProvinces || provinces.length === 0}
					>
						<option value="">
							{loadingProvinces ? $i18n.t('Loading...') : $i18n.t('Select a province')}
						</option>
						{#each provinces as province (province.id)}
							<option value={province.id}>{province.name}</option>
						{/each}
					</select>
				</div>

				<div>
					<label for="gateway-department" class={label}>{$i18n.t('Department')}</label>
					<select
						id="gateway-department"
						bind:value={departmentId}
						class={field}
						disabled={busy || !provinceId || loadingDepartments}
					>
						<option value="">
							{loadingDepartments ? $i18n.t('Loading...') : $i18n.t('Select a department')}
						</option>
						{#each departments as department (department.id)}
							<option value={department.id}>{department.name}</option>
						{/each}
					</select>
				</div>

				<label
					class="flex cursor-pointer items-start gap-2 text-xs text-base-700 dark:text-base-300"
				>
					<input
						type="checkbox"
						bind:checked={consent}
						class="mt-0.5 size-3.5 shrink-0 rounded border-base-300 accent-base-900 dark:accent-base-100"
						disabled={busy}
						on:change={() => (error = '')}
					/>
					<span>{$i18n.t('I agree to the terms of use and the privacy policy.')}</span>
				</label>
			</div>

			{#if error}
				<p role="alert" class="mt-2 text-xs text-red-600 dark:text-red-400">{error}</p>
			{/if}

			<button class="mt-4 {primary}" type="submit" aria-disabled={busy || !consent}>
				{$i18n.t('Get code')}
				{#if busy}<Spinner className="size-3.5" />{/if}
			</button>
		</form>
	{/if}
</div>
