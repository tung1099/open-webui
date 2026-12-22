import { WEBUI_API_BASE_URL } from '$lib/constants';

export type HubSkill = {
	namespace: string;
	slug: string;
	name: string;
	description: string;
	downloads: number;
	stars: number;
	updated_at: string | null;
	version: string | null;
};
export type HubSkillDetail = HubSkill & {
	owner: string | null;
	files: { path: string; size: number | null }[];
	content: string | null;
};

const request = async (token: string, path: string) => {
	const response = await fetch(`${WEBUI_API_BASE_URL}/skillhub${path}`, {
		headers: { authorization: `Bearer ${token}` }
	});
	if (!response.ok) {
		const body = await response.json().catch(() => null);
		throw body?.detail ?? response.statusText;
	}
	return response;
};
const skillPath = ({ namespace, slug }: Pick<HubSkill, 'namespace' | 'slug'>) =>
	`/skills/${encodeURIComponent(namespace)}/${encodeURIComponent(slug)}`;

export const getSkillHub = async (
	token: string
): Promise<{ enabled: boolean; url: string | null }> => (await request(token, '/')).json();

export const searchHubSkills = async (
	token: string,
	params: { q: string; sort: string; page: number }
): Promise<{ items: HubSkill[]; total: number; per_page: number }> =>
	(
		await request(
			token,
			`/skills?${new URLSearchParams({ q: params.q, sort: params.sort, page: String(params.page) })}`
		)
	).json();

export const getHubSkill = async (token: string, skill: HubSkill): Promise<HubSkillDetail> =>
	(await request(token, skillPath(skill))).json();

/** The skill's package, ready for the ordinary skill import. */
export const downloadHubSkill = async (token: string, skill: HubSkill): Promise<File> => {
	const query = skill.version ? `?${new URLSearchParams({ version: skill.version })}` : '';
	const blob = await (await request(token, `${skillPath(skill)}/download${query}`)).blob();
	return new File([blob], 'skill.zip', { type: 'application/zip' });
};
