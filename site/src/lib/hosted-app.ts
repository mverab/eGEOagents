// Hosted app (openspec add-hosted-app): app.egeoagents.com, one paid plan ("Pro").
// The pricing page, /docs/cloud/, their sidebar entries and llms.txt lines, and every
// link to the app ship only when the site is built with PUBLIC_APP_ENABLED=true
// (astro.config.mjs, src/content.config.ts; site/verify.sh checks both states).
// Import this module from .astro/.mdx files only (rendered at build time): client
// scripts read the signup URL from a data attribute, so a build with the flag off
// contains no link to the app at all.

export const APP_ENABLED = import.meta.env.PUBLIC_APP_ENABLED === 'true';
export const AUDIT_ENABLED = import.meta.env.PUBLIC_AUDIT_ENABLED === 'true';

const SIGNUP = 'https://app.egeoagents.com/signup';

/**
 * Signup link with the site's UTM convention (same keys as the Stripe links):
 * utm_source=egeoagents, utm_medium = where the link sits, utm_campaign=hosted_app.
 */
export function signupUrl(medium: string, content?: string): string {
	const params = new URLSearchParams({
		utm_source: 'egeoagents',
		utm_medium: medium,
		utm_campaign: 'hosted_app',
	});
	if (content) params.set('utm_content', content);
	return `${SIGNUP}?${params.toString()}`;
}
