# Phase 2C Part 1 — production verification

Verified on 19 November 2026. **SEO IMPLEMENTED AND SEARCH CONSOLE SUBMITTED**. This records the verified application source `825ead4897b1a344952eb17f3240a28bf67075bc`; a subsequent documentation-only commit may become the latest production SHA.

## Final public page

- Canonical: https://uniflyleaf.vercel.app/landing/ . The existing new-domain root redirects there.
- Title: **UniFlyleaf | AI University Handbook Assistant**
- Description: **Ask questions about university handbooks with UniFlyleaf. Get AI-powered answers with supporting page references to help you understand university rules, policies, and student information.**
- Open Graph and Twitter metadata reference the canonical hostname and an existing approved navy brand image, copied unchanged to a public landing asset. The SVG favicon reuses the existing approved mark. The files return HTTP 200. Cross-platform social-card cropping was not independently verified.
- JSON-LD: WebSite and EducationalApplication/SoftwareApplication facts only; no ratings or university endorsements. The Arabic brand `يوني فلاي ليف` is an alternateName.
- At the owner's explicit request, the added visible Arabic introduction and expanded FAQ were removed. The published body markup, including scripts and visible copy, was compared byte-for-byte with the pre-SEO approved body at `f6ec28b` and matched. No keywords are hidden in the body. Arabic query research remains documentation, not a claim of an Arabic application interface.

## Problems found and fixes

1. Missing description and incomplete sharing metadata: added to a proper document head with the existing canonical page.
2. Missing robots and sitemap (both previously HTTP 404): both now publicly return 200, with valid XML and one final public URL.
3. Application URLs were not explicitly excluded: configured X-Robots-Tag, then discovered static directory HTML did not receive that header in production. Added explicit HTML noindex metadata to authentication, callback, chat and legacy alias pages. API responses do carry the noindex header. Access controls were retained; noindex is not an authorization boundary.
4. Old-domain static-directory redirects bypassed source-config redirects: added a narrowly scoped project routing rule for old-host `/`, `/landing` and `/landing/` before the existing root rule. These now return 308 to the canonical page. Old authentication and API paths still return their normal responses. See [recorded routing configuration](vercel-routing.json).
5. Search Console ownership/sitemap/indexing request were not established for the intended account: completed below.

## University research

Exactly 50 distinct institutions are documented with official-name sources, verified short names where found, five full-name keyword combinations each, availability and future content opportunities. The inventory contains 20 public universities, 25 private universities and five international branch campuses in Malaysia. MQR campus duplicates were consolidated. Source naming variants and historical names are identified rather than treated as different universities.

Only City University Malaysia's International Student Handbook collection is supported. The other 49 are planned research candidates, not available collections or promised dates. No university pages, database rows or new handbooks were published.

- [Human-readable list and primary sources](malaysian-university-keywords.md)
- [JSON inventory](malaysian-universities.json)
- [250-phrase CSV](malaysian-university-keywords.csv)
- [English/Arabic strategy and future metadata templates](strategy.md)

## Google Search Console — live results

- Account visibly confirmed: **dev.bandar.k@gmail.com**.
- URL-prefix property: **https://uniflyleaf.vercel.app/**.
- Ownership: **Ownership verified**, using the issued HTML meta tag deployed in the homepage head. Retain it.
- Sitemap: **https://uniflyleaf.vercel.app/sitemap.xml** — submitted successfully; table status **Success**, **1 discovered page**.
- Inspected canonical homepage: **https://uniflyleaf.vercel.app/landing/**.
- Google Index result: **Discovered – currently not indexed**, no prior crawl recorded. This is confirmed evidence for the current absence from search, not proof of a robots block or a ranking penalty.
- Live smartphone inspection: **URL is available to Google**; **Page can be indexed**; **Crawl allowed: Yes**; **Page fetch: Successful**; **Indexing allowed: Yes**.
- User-declared canonical: **https://uniflyleaf.vercel.app/landing/**. Google-selected canonical is **only determined after indexing**.
- Indexing request: **Indexing requested**; Google confirmed addition to a priority crawl queue. No duplicate request was submitted.
- New-property aggregate reports were still processing. No immediate index inclusion, traffic, first-page ranking or completed Core Web Vitals assessment is claimed.

## Focused checks and performance

- 23 focused tests passed across SEO, Landing and authentication callback/OTP behavior. After the owner-directed copy restoration, all 12 SEO/Landing tests passed again. No backend suite or Groq calls were used for this task.
- Production checks: landing 200; robots 200; sitemap 200; favicon/share image 200; auth/chat HTML 200 with noindex; options 200; anonymous profile/quota 401; old public homepage 308; old authentication/options 200. Auth JavaScript files matched the unchanged source hashes.
- Valid XML sitemap has exactly one canonical URL and no private or planned-university routes. Original baseline and embedded library HTML are excluded with noindex headers.
- Responsive inspection at 393 × 852 confirmed readable Arabic wrapping during its brief initial publication; that extra paragraph was subsequently removed at the owner's request. The approved layout, CSS and section order were preserved. This was browser emulation, not a physical-phone test.
- Chrome Lighthouse 13.5.0 mobile laboratory audit (emulated Moto G Power): **SEO 100/100**, **Performance 73/100**, FCP **1.3 s**, LCP **1.5 s**, TBT **600 ms**, CLS **0.22**. These are one local audit's results, not field-user metrics or a ranking guarantee. The blocking time and layout shift remain performance opportunities in the approved animated page; no runtime animation redesign was undertaken.
- The separate free PageSpeed API attempt returned 429 RESOURCE_EXHAUSTED; it was not retried or bypassed with a new key. The successful Chrome audit supplied the laboratory measurements instead.
- Git diff checks passed. No Render, Supabase, AI behavior, quotas, authentication logic, privacy/terms implementation or Phase 2C Part 2 work was performed. Only indexing metadata was added to existing application HTML.

## Handoff

No manual ownership or sitemap action remains. Google controls subsequent crawling, indexing, canonical selection and ranking. Review Search Console after it processes new data; do not repeatedly submit the same indexing request. Performance optimization and a real-device usability pass remain separate follow-up work, not a confirmed crawl/indexing blocker.
