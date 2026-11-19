# Phase 2C Part 1 — SEO strategy

Canonical public page: https://uniflyleaf.vercel.app/landing/ . The existing root URL redirects there; the sitemap lists the final 200 URL rather than the redirect. English remains the interface language. The owner explicitly requested restoring all original visible landing-page copy; no Arabic introduction or additional visible keyword copy remains. There is no separate Arabic version or `hreflang` claim.

## Brand and general query families

Use naturally where the page is genuinely useful: UniFlyleaf; Uni Flyleaf; UniFlyleaf AI; UniFlyleaf Student Assistant; AI University Handbook Assistant; University Student Assistant; AI University Assistant; University Handbook Chatbot; AI Assistant for University Students; University Handbook Questions and Answers; Ask Questions About University Handbooks; University Rules and Regulations Assistant; AI University Student Support; University Academic Handbook Assistant.

These are editorial targets, not measured search-volume or ranking claims. No `meta keywords` tag, hidden keyword block, or repetition of every variation is used.

## City University Malaysia priority

The university's own [homepage](https://city.edu.my/) uses City University Malaysia, City U and CityU. [MQA](https://www.mqa.gov.my/mqr/english/eakrbyipts.cfm) lists City University. These identify the Malaysian institution, not similarly named overseas universities. UniFlyleaf has no official affiliation or endorsement.

English research inventory:

- City U Handbook
- City University Handbook
- City University Malaysia Handbook
- City University Malaysia Student Handbook
- City University Malaysia Academic Handbook
- City University Malaysia Rules and Regulations
- City University Student Guide
- City U Student Handbook
- City University Malaysia Student Rules
- City University Malaysia Academic Regulations

Arabic research inventory:

- سيتي هاند بوك
- سيتي يونيفرسيتي هاند بوك
- دليل جامعة سيتي
- دليل طلاب جامعة سيتي
- كتيب تعليمات سيتي
- كتيب تعليمات جامعة سيتي
- قوانين جامعة سيتي
- لوائح جامعة سيتي
- دليل الطالب جامعة سيتي

The existing FAQ prioritizes the actual International Student Handbook collection and source-page checking. The query variants do not assert that a separate Academic Handbook has been ingested or that every edition is current. The original visible copy is preserved. Additional wording proposed for City-related queries remains research only, not published keyword text.

## Arabic brand and discovery

Exact brand: **يوني فلاي ليف**.

Candidate query families: يوني فلاي ليف الذكاء الاصطناعي؛ يوني فلاي ليف مساعد الطلاب؛ يوني فلاي ليف دليل الجامعات؛ مساعد جامعي بالذكاء الاصطناعي؛ مساعد الطلاب الجامعيين؛ دليل الجامعات الماليزية؛ دليل الطالب الجامعي؛ كتيب تعليمات الجامعة؛ أنظمة ولوائح الجامعات؛ مساعد لفهم دليل الجامعة.

At the owner’s request, the Arabic introduction was removed and original visible copy restored. The exact Arabic brand remains a UTF-8 `alternateName` in WebSite structured data; Arabic query families remain documentation only. No hidden keyword block, separate Arabic page or full Arabic-interface claim is published.

## Fifty-university expansion

See [the verified 50-university inventory](malaysian-university-keywords.md), [JSON](malaysian-universities.json) and [CSV](malaysian-university-keywords.csv). Only City is supported today. The other 49 are planned candidates. No additional university content pages, handbooks, availability flags or database records are created by this SEO work.

Before publishing any future university page:

1. Verify the exact institution/campus, current official name and abbreviation.
2. Review the source edition, scope, redistribution permissions and ingestion/answer acceptance.
3. Publish useful original guidance plus supported citations, not copied handbook chapters.
4. Expose an accurate availability label; never claim endorsement.
5. Add its canonical page to the sitemap only after substantive content and the advertised collection exist.

Reusable metadata template, not a currently deployed route:

- Path: `/universities/{verified-slug}/`
- Title: `{Official Name} Handbook Assistant | UniFlyleaf`
- Description: `Ask questions about the supported {Official Name} {verified handbook title/edition}. Check answers against cited pages. An independent student-led project.`
- Canonical/OG URL: `https://uniflyleaf.vercel.app/universities/{verified-slug}/`
- Public content: actual collection status, edition/scope, supported use cases, citation-checking instructions, independent-project notice and a working collection link.
- Do not create an empty route or add it to structured data or the sitemap while the collection is only planned.

## Crawl and index controls

Public HTML contains its text and metadata before JavaScript runs. The interactive bookshelf stays an enhancement, not the sole source of collection availability. Structured data describes only the actual WebSite and independent educational application, with no ratings, rankings or university endorsement.

Private/application HTML includes a `noindex,nofollow,noarchive` meta tag, with `X-Robots-Tag` also configured for these routes. The live Vercel static-directory responses did not inherit the configured header, so the HTML directive is the verified fallback; proxied API responses did carry the header. Authentication code and API authentication remain intact. Auth/chat HTML is not disallowed in robots, so crawlers can observe noindex. The API is disallowed separately. Robots rules are not access controls: Supabase/backend authentication remains the privacy boundary. See [Google noindex guidance](https://developers.google.com/search/docs/crawling-indexing/block-indexing).

Old-host public landing URLs redirect permanently to the canonical host, while old authentication callbacks and API paths remain functional during the transition. Baseline and embedded shelf HTML are noindex. Only the final canonical landing page appears in the sitemap.

Search Console must verify ownership, accept the sitemap and inspect the final URL. A submitted indexing request is not proof that Google indexed or ranked the site. Rankings and crawl timing are controlled by Google. Field Core Web Vitals require real-user data; do not replace that claim with a local timing sample.
