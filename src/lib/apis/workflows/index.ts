import { WEBUI_API_BASE_URL } from '$lib/constants';
import type { Trace, Workflow } from '$lib/components/agents/workflow';

const BASE = `${WEBUI_API_BASE_URL}/workflows`;

export type SavedWorkflow = {
	id: string;
	name: string;
	data: Pick<Workflow, 'nodes' | 'edges' | 'template' | 'settings'>;
	is_active: boolean;
	webhook_token: string | null;
	/** Nanoseconds. */
	next_run_at: number | null;
	updated_at: number;
};
export type WorkflowAccess = { schedule: boolean; webhook: boolean };
export type WorkflowRunSummary = {
	id: string;
	workflow_id: string;
	trigger: 'schedule' | 'webhook' | 'mcp' | 'error';
	status: 'running' | 'success' | 'error';
	error: string | null;
	started_at: number;
	finished_at: number | null;
};
export type WorkflowRun = WorkflowRunSummary & {
	input: unknown;
	answer: string | null;
	trace: Trace[] | null;
};
export type Credential = {
	id: string;
	name: string;
	type: 'bearer' | 'header' | 'basic' | 'query' | 'gmail';
	domain: string;
};
export type McpKey = { id: string; name: string; created_at: number; last_used_at: number | null };
export type McpConnection = {
	/** The site's configured address, or empty. */
	site: string;
	/** The address the server itself was reached at. */
	server: string;
	path: string;
	allowed: boolean;
	keys: McpKey[];
	/** The workflows an AI app can call now. */
	tools: { id: string; name: string; title: string; description: string }[];
};
export type CredentialForm = Omit<Credential, 'id'> & { key: string; value: string };

const send = async (
	token: string,
	method: string,
	path: string,
	body?: object,
	signal?: AbortSignal
) => {
	const res = await fetch(BASE + path, {
		method,
		signal,
		headers: {
			Accept: 'application/json',
			...(body && { 'Content-Type': 'application/json' }),
			...(token && { authorization: `Bearer ${token}` })
		},
		body: body && JSON.stringify(body)
	});
	if (res.ok) return res;
	const detail = (await res.json().catch(() => null))?.detail;
	throw Error(typeof detail === 'string' ? detail : `Máy chủ báo lỗi ${res.status}.`);
};
const call = async (token: string, method: string, path: string, body?: object) =>
	(await send(token, method, path, body)).json();
const at = encodeURIComponent;

export const getWorkflows = (token: string): Promise<SavedWorkflow[]> => call(token, 'GET', '/');
export const getWorkflowAccess = (token: string): Promise<WorkflowAccess> =>
	call(token, 'GET', '/access');
export const saveWorkflow = (
	token: string,
	id: string,
	form: Pick<SavedWorkflow, 'name' | 'data'>
): Promise<SavedWorkflow> => call(token, 'PUT', `/${at(id)}`, form);
export const deleteWorkflow = (token: string, id: string): Promise<boolean> =>
	call(token, 'DELETE', `/${at(id)}`);
export const setWorkflowActive = (
	token: string,
	id: string,
	active: boolean
): Promise<SavedWorkflow> => call(token, 'POST', `/${at(id)}/active`, { active });
export const renewWorkflowWebhook = (token: string, id: string): Promise<SavedWorkflow> =>
	call(token, 'POST', `/${at(id)}/webhook`);
export const workflowHookUrl = (flow: Pick<SavedWorkflow, 'id' | 'webhook_token'>) =>
	new URL(`${BASE}/hooks/${flow.id}/${flow.webhook_token}`, window.location.href).href;

export const getWorkflowRuns = (token: string, id: string): Promise<WorkflowRunSummary[]> =>
	call(token, 'GET', `/${at(id)}/runs`);
export const getWorkflowRun = (token: string, runId: string): Promise<WorkflowRun> =>
	call(token, 'GET', `/runs/${at(runId)}`);
export const deleteWorkflowRuns = (token: string, id: string): Promise<boolean> =>
	call(token, 'DELETE', `/${at(id)}/runs`);

export const getCredentials = (token: string): Promise<Credential[]> =>
	call(token, 'GET', '/credentials');
export const saveCredential = (
	token: string,
	form: CredentialForm,
	id?: string
): Promise<Credential> => call(token, 'POST', id ? `/credentials/${at(id)}` : '/credentials', form);
export const deleteCredential = (token: string, id: string): Promise<boolean> =>
	call(token, 'DELETE', `/credentials/${at(id)}`);

/** Runs a workflow on the server, saved or not, and reports each step as it starts and ends. */
export const runWorkflow = async (
	token: string,
	form: {
		workflow: SavedWorkflow['data'];
		item: unknown;
		messages: { role: string; content: string }[];
		until?: string;
	},
	report: (step: Trace) => void,
	signal: AbortSignal
): Promise<string> => {
	const res = await send(token, 'POST', '/run', form, signal);
	const reader = res.body!.pipeThrough(new TextDecoderStream()).getReader();
	let rest = '';
	for (;;) {
		const { value, done } = await reader.read();
		if (done) throw Error('Mất kết nối với máy chủ trong lúc chạy.');
		const lines = (rest + value).split('\n');
		rest = lines.pop()!;
		for (const line of lines) {
			if (!line) continue;
			const message = JSON.parse(line);
			if (message.type === 'step') report(message.step);
			else if (message.type === 'error') throw Error(message.error);
			else return message.answer;
		}
	}
};

export const getMcpConnection = (token: string): Promise<McpConnection> =>
	call(token, 'GET', '/mcp/connection');
export const createMcpKey = (token: string, name: string): Promise<McpKey & { key: string }> =>
	call(token, 'POST', '/mcp/keys', { name });
export const deleteMcpKey = (token: string, id: string): Promise<boolean> =>
	call(token, 'DELETE', `/mcp/keys/${at(id)}`);
