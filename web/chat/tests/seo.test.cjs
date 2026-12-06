const {test}=require('node:test'),assert=require('node:assert/strict'),{readFileSync,existsSync}=require('node:fs'),{resolve}=require('node:path'),{JSDOM}=require('jsdom');
const root=resolve(__dirname,'../../..'),web=resolve(root,'web');
const read=file=>readFileSync(resolve(web,file),'utf8');
const config=JSON.parse(read('vercel.json'));
const dom=new JSDOM(read('landing/index.html'),{url:'https://uniflyleaf.vercel.app/landing/'}),doc=dom.window.document;
const value=selector=>doc.querySelector(selector)?.content;
test('landing exposes complete SEO metadata before JavaScript and one canonical H1',()=>{
 assert.equal(doc.title,'UniFlyleaf | AI University Handbook Assistant');
 assert.equal(value('meta[name="description"]'),'Ask questions about university handbooks with UniFlyleaf. Get AI-powered answers with supporting page references to help you understand university rules, policies, and student information.');
 assert.equal(doc.querySelector('link[rel="canonical"]').href,'https://uniflyleaf.vercel.app/landing/');
 assert.equal(doc.querySelectorAll('h1').length,1);
 for(const key of ['title','description','url','image','type','site_name'])assert.ok(value(`meta[property="og:${key}"]`));
 for(const key of ['card','title','description','image'])assert.ok(value(`meta[name="twitter:${key}"]`));
 assert.equal(value('meta[name="robots"]'),'index,follow,max-image-preview:large');
 assert.ok(doc.head.querySelector('meta[name="google-site-verification"]'));
 assert.equal(doc.querySelector('meta[name="keywords"]'),null);
 const image=new URL(value('meta[property="og:image"]'));assert.equal(image.host,'uniflyleaf.vercel.app');assert.ok(existsSync(resolve(web,'.'+image.pathname)));
 assert.ok(read('favicon.svg').includes('viewBox="0 0 64 64"'));
});
test('approved visible copy is preserved including the new demo link and Arabic brand metadata',()=>{
 assert.equal(doc.querySelector('[lang="ar"][dir="rtl"]'),null);
 assert.ok(doc.querySelector('script[type="application/ld+json"]').textContent.includes('يوني فلاي ليف'));
 assert.deepEqual([...doc.querySelector('main').children].filter(x=>x.tagName==='SECTION').map(x=>x.id),['how','experience','about','comparison','faq']);
 assert.equal(doc.querySelector('.hero-trial').getAttribute('href'),'/demo/');
 const normalized=doc.querySelector('#about .lead').textContent.replace(/\s+/g,' ').trim();
 assert.equal(normalized,'Built for university teams. Designed to give students answers they can verify.');
 assert.match(doc.querySelector('#faq').textContent,/How does our university get started/);
 assert.equal(doc.querySelectorAll('#faq .qa').length,5);
});
test('structured data describes only the supported independent application without fabricated ratings',()=>{
 const data=JSON.parse(doc.querySelector('script[type="application/ld+json"]').textContent);
 assert.deepEqual(data['@graph'].map(x=>x['@type']),['WebSite','SoftwareApplication']);
 assert.match(data['@graph'][1].description,/City University Malaysia/);
 assert.equal(data['@graph'][1].applicationCategory,'EducationalApplication');
 assert.ok(!JSON.stringify(data).includes('aggregateRating'));
});
test('sitemap lists only the final public URL and private routes receive noindex without altering auth or API routing',()=>{
 const sitemap=new JSDOM(read('sitemap.xml'),{contentType:'application/xml'}).window.document;
 assert.deepEqual([...sitemap.querySelectorAll('loc')].map(x=>x.textContent),['https://uniflyleaf.vercel.app/landing/']);
 const robots=read('robots.txt');assert.match(robots,/Sitemap: https:\/\/uniflyleaf.vercel.app\/sitemap.xml/);assert.match(robots,/Disallow: \/api\//);assert.ok(!robots.includes('Disallow: /\n'));
 for(const source of ['/auth/:path*','/chat/:path*','/api/:path*','/landing/library.html','/landing/UniFlyleaf-Landing.html'])assert.ok(config.headers.find(x=>x.source===source)?.headers.some(x=>x.key==='X-Robots-Tag'&&x.value.includes('noindex')));
 assert.ok(config.headers.find(x=>x.source==='/auth/:path*').headers.some(x=>x.key==='Referrer-Policy'&&x.value==='no-referrer'));
 const proxy=config.rewrites.find(x=>x.destination==='https://university-handbook-pilot.onrender.com/api/:path*');
 assert.ok(proxy?.source.startsWith('/api/:path('));
 const match=new RegExp('^/api/'+proxy.source.slice('/api/:path'.length)+'$');
 assert.ok(match.test('/api/pilot/contexts'));
 assert.ok(match.test('/api/pilot/universities/example'));
 assert.ok(!match.test('/api/city-demo'));
 assert.ok(!match.test('/api/city-demo/'));
 assert.ok(config.redirects.every(x=>x.permanent&&x.has[0].value==='university-student-assistant.vercel.app'&&!x.source.includes('auth')));
});
test('auth and chat directory pages carry HTML noindex independently of platform headers',()=>{
 for(const path of ['auth/index.html','auth/sign-in/index.html','auth/sign-up/index.html','auth/reset-password/index.html','auth/verify-email/index.html','auth/create-new-password/index.html','auth/signin/index.html','auth/signup/index.html','auth/reset/index.html','auth/password/index.html','auth/verify/index.html','chat/index.html','chat/preview.html']){
  const html=new JSDOM(read(path)).window.document;
  assert.match(html.head.querySelector('meta[name="robots"]')?.content||'',/noindex/);
 }
});
test('university inventory is exactly fifty distinct institutions with five phrases, sources and honest availability',()=>{
 const rows=JSON.parse(readFileSync(resolve(root,'docs/seo/malaysian-universities.json'),'utf8')).universities;
 assert.equal(rows.length,50);assert.equal(new Set(rows.map(x=>x.official_name.toLowerCase())).size,50);
 assert.equal(rows.filter(x=>x.support_status==='supported_collection').length,1);
 assert.equal(rows.find(x=>x.support_status==='supported_collection').official_name,'City University Malaysia');
 for(const row of rows){assert.equal(row.search_phrases.length,5);assert.ok(row.sources.length);assert.ok(row.future_content_opportunity);assert.ok(row.sources.every(x=>/^https:\/\//.test(x)));}
 assert.equal(rows.filter(x=>x.institution_type==='public').length,20);
});
