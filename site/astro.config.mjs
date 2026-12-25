// @ts-check
import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';
import sitemap from '@astrojs/sitemap';
import { readFile, writeFile } from 'node:fs/promises';

const ogImage = 'https://egeoagents.com/og-image.png';

// Free URL audit (openspec add-public-url-audit): the landing form, the docs page,
// its sidebar entry and its llms.txt line ship only when the API is live.
// .github/workflows/site.yml sets the flag; src/content.config.ts drops the page.
const auditEnabled = process.env.PUBLIC_AUDIT_ENABLED === 'true';
const AUDIT_DOCS_PATH = '/docs/url-audit/';

// Hosted app (openspec add-hosted-app): /pricing/, /docs/cloud/, /terms/, /privacy/,
// /compare/ai-visibility-trackers/, their sidebar entries,
// their llms.txt and llms-full.txt lines and every link to app.egeoagents.com ship only
// when the app is live. Same mechanism as the audit; verify.sh checks both states.
const appEnabled = process.env.PUBLIC_APP_ENABLED === 'true';
const APP_PATHS = ['/pricing/', '/docs/cloud/', '/terms/', '/privacy/', '/compare/ai-visibility-trackers/'];

/** Paths whose lines are removed from the built llms.txt and llms-full.txt. */
const gatedPaths = [...(auditEnabled ? [] : [AUDIT_DOCS_PATH]), ...(appEnabled ? [] : APP_PATHS)];

/** Removes the llms.txt / llms-full.txt lines of pages that this build leaves out. */
const gatedLlmsTxt = {
	name: 'egeo-gated-llms-txt',
	hooks: {
		'astro:build:done': async ({ dir }) => {
			if (gatedPaths.length === 0) return;
			for (const name of ['llms.txt', 'llms-full.txt']) {
				const file = new URL(name, dir);
				const text = await readFile(file, 'utf8');
				const kept = text
					.split('\n')
					.filter((line) => !gatedPaths.some((path) => line.includes(`https://egeoagents.com${path}`)));
				await writeFile(file, kept.join('\n'));
			}
		},
	},
};

const globalSchema =JSON.stringify({
	'@context': 'https://schema.org',
	'@type': 'Organization',
	name: 'E-GEO',
	url: 'https://egeoagents.com',
	sameAs: [
		'https://github.com/mverab/eGEOagents',
		'https://arxiv.org/abs/2511.20867',
	],
	founder: {
		'@type': 'Person',
		name: 'Miguel Vera',
		sameAs: ['https://github.com/mverab'],
	},
});

export default defineConfig({
	site: 'https://egeoagents.com',
	integrations: [
		starlight({
			title: 'E-GEO',
			description:
				'E-GEO — open-source Generative Engine Optimization (GEO) & Answer Engine Optimization (AEO) toolkit (Python CLI + Claude Code skills), based on published GEO research (arXiv:2511.20867).',
			social: [
				{
					icon: 'github',
					label: 'GitHub',
					href: 'https://github.com/mverab/eGEOagents',
				},
			],
			components: {
				Footer: './src/components/Footer.astro',
			},
			editLink: {
				baseUrl: 'https://github.com/mverab/eGEOagents/edit/main/site/',
			},
			head: [
				{ tag: 'meta', attrs: { property: 'og:image', content: ogImage } },
				{ tag: 'meta', attrs: { property: 'og:image:width', content: '1200' } },
				{ tag: 'meta', attrs: { property: 'og:image:height', content: '630' } },
				{ tag: 'meta', attrs: { name: 'twitter:image', content: ogImage } },
				{
					tag: 'script',
					attrs: { type: 'application/ld+json' },
					content: globalSchema,
				},
			],
			sidebar: [
				{
					label: 'Documentation',
					items: [
						{ label: 'Getting Started', slug: 'docs/getting-started' },
						...(auditEnabled ? [{ label: 'Free URL Audit', slug: 'docs/url-audit' }] : []),
						...(appEnabled
							? [
									{ label: 'Hosted App', slug: 'docs/cloud' },
									{ label: 'Pricing', slug: 'pricing' },
								]
							: []),
						{ label: 'How It Works', slug: 'docs/how-it-works' },
						{ label: 'CLI Reference', slug: 'docs/cli' },
						{ label: 'MCP-Based Validation', slug: 'docs/mcp-server' },
						{ label: 'GEO Loop', slug: 'docs/geo-loop' },
						{ label: 'Evaluation Harness', slug: 'docs/evaluation' },
						{ label: 'FAQ', slug: 'docs/faq' },
						{ label: 'Research', slug: 'research' },
					],
				},
				{
					label: 'Concepts',
					items: [
						{ label: 'What is GEO?', slug: 'concepts/what-is-geo' },
						{ label: 'What is AEO?', slug: 'concepts/what-is-aeo' },
						{ label: 'GEO vs SEO', slug: 'concepts/geo-vs-seo' },
						{ label: 'What is llms.txt?', slug: 'concepts/what-is-llms-txt' },
						{ label: 'The 10 GEO Features', slug: 'concepts/geo-features' },
					],
				},
				{
					label: 'Guides',
					items: [
						{ label: 'Rank in ChatGPT Search', slug: 'guides/rank-in-chatgpt-search' },
						{ label: 'Get Cited by Perplexity', slug: 'guides/rank-in-perplexity' },
						{ label: 'Track AI Citations', slug: 'guides/track-ai-citations' },
					],
				},
				{
					label: 'Compare',
					items: [
						{
							label: 'E-GEO vs geo-optimizer-skill',
							slug: 'compare/e-geo-vs-geo-optimizer-skill',
						},
						{ label: 'Open-Source GEO Tools in 2026', slug: 'compare/geo-tools-2026' },
						...(appEnabled
							? [{ label: 'Hosted AI Visibility Trackers', slug: 'compare/ai-visibility-trackers' }]
							: []),
					],
				},
			],
		}),
		sitemap(),
		gatedLlmsTxt,
	],
});
