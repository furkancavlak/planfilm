"""Static checks for the guided Studio page and its optional model agents.

The browser behaviour is exercised with Playwright separately; these offline checks guard
the markup contract, the local default, consent and the HTML-injection boundary.
"""

import re
import unittest
from html.parser import HTMLParser

from web_source import read
# Elements created by flow.js itself rather than present in flow.html.
DYNAMIC_IDS = {"variant", "layout", "windows", "passages"}
STAGES = ("architecture", "width", "design", "draft", "critic", "revision")
TERMINAL = ("done", "error", "cancelled")


class Markup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.inputs = []
        self.scripts = []
        self.text = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.append(attrs["id"])
        if tag == "input":
            self.inputs.append(attrs)
        if tag == "script":
            self.scripts.append(attrs)
        if tag in ("script", "style"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.text.append(data)


def block(js, start):
    """Source from ``start`` to the first closing brace at column 0."""
    begin = js.index(start)
    return js[begin : js.index("\n}\n", begin) + 2]


def oneline(source):
    # Ignore JS line wrapping while preserving the text inside each literal.
    return re.sub(r"\n[ \t]*", "", source)


class FlowPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = read("flow.html")
        cls.js = read("flow.js")
        cls.css = read("flow.css")
        cls.markup = Markup()
        cls.markup.feed(cls.html)
        cls.visible = " ".join(" ".join(cls.markup.text).split())

    def test_ids_are_unique_and_every_lookup_exists(self):
        ids = self.markup.ids
        self.assertEqual(len(ids), len(set(ids)), "duplicate id in flow.html")
        used = set(re.findall(r"\$\('([A-Za-z][\w-]*)'\)", self.js + read("scene.js")))
        self.assertTrue({"aiRun", "aiConsent", "aiLogin", "aiRefresh", "privacy", "aiWait"} <= used)
        self.assertEqual(used - set(ids) - DYNAMIC_IDS, set())
        for page in ("plan", "request", "review", "result"):
            self.assertIn(page, ids)

    def test_local_is_default_and_consent_is_never_pre_given(self):
        radios = [i for i in self.markup.inputs if i.get("name") == "aiProvider"]
        self.assertEqual([r["value"] for r in radios], ["local", "claude", "codex", "fable"])
        self.assertEqual([r["value"] for r in radios if "checked" in r], ["local"])
        consent = next(i for i in self.markup.inputs if i.get("id") == "aiConsent")
        self.assertEqual(consent.get("type"), "checkbox")
        self.assertNotIn("checked", consent)
        self.assertIn("ai.consent=false", self.js)
        self.assertRegex(self.html, r'id="aiAccount"[^>]*hidden')
        self.assertRegex(self.html, r'id="aiRun"[^>]*hidden')
        self.assertRegex(self.html, r'id="aiWait"[^>]*hidden')

    def test_disclosure_names_what_is_sent_quota_and_no_credentials(self):
        for text in (
            "Çizim (yalnız pikselleri), sayısal özetler, yerleşim şemaları ve Blender taslağı",
            "Yazdığın istek, dosya adı ve meta veri gönderilmez",
            "özel bilgileri",
            "Hesabının kotası kullanılır, ek ücret doğabilir",
            "token istemez",
            # Consent is per tab and covers the drawings chosen after it.
            "Bu sekme kapanana kadar seçeceğim yeni JPG/PNG",
        ):
            self.assertIn(text, self.visible)
        # The user's text is never sent, so no copy may claim it is.
        self.assertNotIn("isteğin ve", self.visible)
        self.assertNotIn("CLI", self.visible)
        for label in ("Claude Code · Opus 5.5", "Codex · Astra 6.3", "Claude Code · Fable 5.2"):
            self.assertIn(label, self.js)
        # The director sends the request too; the disclosure says so.
        self.assertIn("Önizlemeyi modelle hazırlarsan yazdığın istek, plan, sahne seçimleri ve Blender kareleri", self.visible)

    def test_privacy_footer_matches_what_is_sent(self):
        self.assertIn('id="privacy">Planın bu bilgisayarda işlenir.<', self.html)
        account = block(self.js, "function aiAccount(")
        self.assertIn(
            "t('Plan bu bilgisayarda işlenir · onayınla çizim, yazdığın istek, plan özeti ve "
            "Blender kareleri {provider} hesabına gider.',{provider:AI[p]})",
            account,
        )
        self.assertIn("'Planın bu bilgisayarda işlenir.'", account)
        self.assertNotIn("özet '+AI", self.js)
        self.assertIn("cloud&&ai.consent?", account)

    def test_product_labels_without_redundant_wording(self):
        for stale in ("Gerçek model", "Yerel sezgisel", "'Model · '", "Model ajanları", "CLI kurulu"):
            self.assertNotIn(stale, self.js)
        panel = block(self.js, "function directionPanel(")
        self.assertIn("model?AI[origin]:'Yerel'", panel)
        self.assertIn("node('span',AI[job.provider],'source model')", block(self.js, "function aiProposal("))

    def test_login_and_status_stay_visible_without_credentials(self):
        account = block(self.js, "function aiAccount(")
        self.assertIn("$('aiLogin').hidden=!installed", account)
        self.assertIn("'Başka hesapla giriş yap'", account)
        self.assertIn("t('Oturum açık · {provider}',{provider:AI[p]})", account)
        for secret in ("password", "apiKey", "api_key", "Authorization", "localStorage"):
            self.assertNotIn(secret, self.js)

    def test_login_command_is_shown_as_text_with_a_copy_button(self):
        login = block(self.js, "async function aiLogin(")
        self.assertIn("res.window===false?", login)
        self.assertIn("if(!already)ai.loginCommand=null", login)
        account = block(self.js, "function aiAccount(")
        self.assertIn("$('aiCommand').hidden=!installed||!ai.loginCommand", account)
        self.assertIn("$('aiCommandText').textContent=ai.loginCommand||''", account)
        self.assertIn("navigator.clipboard.writeText($('aiCommandText').textContent)", self.js)
        for name in ("aiCommand", "aiCommandText", "aiCommandCopy"):
            self.assertIn(f'id="{name}"', self.html)

    def test_no_html_injection_paths(self):
        # The only innerHTML is the fixed SVG icon table.
        self.assertEqual(self.js.count("innerHTML"), 1)
        self.assertIn("icons[i.dataset.icon]", self.js)
        for sink in ("outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
            self.assertNotIn(sink, self.js)
        self.assertTrue(all(s.get("src") == "flow.js" for s in self.markup.scripts))

    def test_model_preview_is_png_data_only(self):
        # The shared check lives in plan.js (also run in Node by test_web_security).
        match = re.search(r"export const PNG_DATA=/(.+)/\n", read("plan.js"))
        self.assertIsNotNone(match)
        pattern = re.compile(match[1].replace("\\/", "/"))
        self.assertTrue(pattern.fullmatch("data:image/png;base64,iVBORw0KGgo="))
        for bad in (
            "data:image/svg+xml;base64,PHN2Zz4=",
            "javascript:alert(1)",
            "https://example.invalid/a.png",
            'data:image/png;base64,AA" onerror="x',
        ):
            self.assertIsNone(pattern.fullmatch(bad), bad)
        self.assertRegex(self.js, r"import \{draw,mediaURL,pngData[\w,\s]*\} from './plan\.js'")
        self.assertIn("const aiPreview=r=>!!pngData(r.preview)", self.js)
        self.assertIn("if(aiPreview(r)){", block(self.js, "function aiProposal("))

    def test_http_contract_and_stages(self):
        for call in (
            "api('ai/status')",
            "api('ai/login',{provider})",
            "'ai/start?provider='",
            "&consent=1',file)",
            "api('ai/bind',{job:job.id,token:analysis.token})",
            "api('ai/poll',{job:job.id})",
            "api('ai/cancel',{job:job.id})",
        ):
            self.assertIn(call, self.js)
        for stage in STAGES:
            self.assertRegex(self.js, rf"\b{stage}:\s*'")
        for stage in TERMINAL:
            self.assertIn(stage + ":'", oneline(self.js))

    def test_unused_stages_are_never_marked_done(self):
        ran = block(self.js, "function aiRan(")
        # Draft only with a real preview, critic only with a critic verdict,
        # revision only when the critic asked for one or the server reported it.
        self.assertIn("aiPreview(job.result||{})||job.direction?.ai?.draft===true", ran)
        self.assertIn("else ran.delete('draft')", ran)
        self.assertIn("s?.agent==='ai-critic'", ran)
        self.assertIn("else ran.delete('critic')", ran)
        self.assertIn("if(critic?.status==='review')ran.add('revision')", ran)
        states = block(self.js, "function aiStates(")
        self.assertIn("ran.has(k)?'done':job.seen.has(k)?'failed':'skipped'", states)
        self.assertNotIn("reached=aiOrder.length", states)
        self.assertIn("job.seen.add(stage)", block(self.js, "function aiUpdate("))
        self.assertIn("skipped:' · yapılmadı'", self.js)
        self.assertIn(".ai-stages li.skipped", self.css)
        self.assertNotRegex(self.css, r"li\.skipped[^{]*\{[^}]*content")

    def test_consent_and_provider_changes_never_start_or_resend(self):
        consent = block(self.js, "$('aiConsent').onchange=")
        provider = block(
            self.js, "for(const r of document.querySelectorAll('input[name=\"aiProvider\"]')){\n  r.onchange"
        )
        for handler in (consent, provider):
            self.assertNotIn("aiAuto(", handler)
            self.assertNotIn("aiStart(", handler)
            self.assertIn("ai.pending=null", handler)
        self.assertIn("aiCancel(", consent)
        self.assertIn("ai.consent=false", provider)
        self.assertNotIn("declined", self.js)

    def test_automatic_start_is_one_shot_per_selected_file(self):
        choose = block(self.js, "function choose(")
        self.assertIn(
            "ai.pending=!json&&ai.provider in AI&&ai.consent?{file:f,provider:ai.provider}:null", choose
        )
        start = block(self.js, "function aiStart(")
        self.assertIn("ai.pending=null", start)
        self.assertIn("provider:ai.provider,file,", start)
        auto = block(self.js, "function aiAuto(")
        self.assertIn("p.provider!==ai.provider", auto)
        self.assertIn("p.file!==file", auto)
        # Approved records never start agents; a different width starts them on Devam only.
        self.assertIn("matchingWidth==null||next", auto)
        self.assertIn("if(!reused)aiAuto(true)", block(self.js, "function aiPrepare("))
        # Explicit start/retry always uses the current provider, drawing and preview.
        run = block(self.js, "function aiRun(")
        self.assertIn("if(locked||!aiOffer())return", run)
        self.assertIn("if(job&&step===2)aiBind(upload)", run)
        offer = block(self.js, "function aiOffer(")
        self.assertIn("aiBindable()", offer)
        self.assertIn("job.token===upload.token?null:'preview'", offer)

    def test_navigation_keeps_the_bound_preview(self):
        nxt = block(self.js, "$('next').onclick=")
        keep = nxt.index("ai.job.token===upload.token")
        self.assertLess(keep, nxt.index("aiPrepare(reused)"))
        self.assertLess(nxt.index("aiPrepare(reused)"), nxt.index("api('preview?width="))
        self.assertIn("Date.now()-upload.at<UPLOAD_KEEP", nxt)
        self.assertIn("const UPLOAD_KEEP=10*60*1000", self.js)
        self.assertIn("aiCancel(", block(self.js, "function aiPrepare("))

    def test_overview_follows_selected_layout_without_trusting_the_browser(self):
        plans = block(self.js, "function variantPlans(")
        self.assertIn("Object.create(null)", plans)
        self.assertIn(
            "id!=='baseline'&&id!=='bare'&&Object.hasOwn(map,id)&&findCandidate(report,id)", plans
        )
        self.assertIn("job.variants=variantPlans(res.variants,d)", self.js)
        self.assertIn("variants:variantPlans(analysis.variants,analysis.direction)", self.js)
        fits = block(self.js, "function fits(")
        self.assertIn("plan.floors.length===base?.floors?.length", fits)
        shown = block(self.js, "function shown(")
        self.assertIn("key==='bare'?upload.barePlan:upload.variants?.[key]", shown)
        self.assertIn("{plan:base,label,missing:true}", shown)
        view = block(self.js, "function planView(")
        self.assertIn("step===3&&!before?draft.plan:view?view.plan:base", view)
        # The base plan is never replaced by a display plan.
        self.assertEqual(re.findall(r"(?m)^\s*base=([^\n;]+)", self.js), ["plan", "state.plan"])
        # Selection changes refresh the overview; the preview request still names only the id.
        self.assertIn("overview()\n    }", block(self.js, "function directionPanel("))
        self.assertIn("if(id==='layout')input.onchange=overview", self.js)
        self.assertIn("variant:variant&&variant!=='bare'?variant:undefined", self.js)

    def test_progress_is_visible_near_the_top(self):
        render = block(self.js, "function aiRender(")
        self.assertIn("step===2?$('outlineNotice'):$('match')", render)
        self.assertIn("aiWait()", render)
        self.assertLess(self.html.index('id="aiWait"'), self.html.index('id="preview"'))
        self.assertLess(self.html.index('id="outlineNotice"'), self.html.index('id="direction"'))

    def test_preview_and_approval_gates_stay_in_place(self):
        self.assertIn("$('preview').disabled=locked||aiHolds()", self.js)
        self.assertIn("$('preview').onclick=()=>!aiHolds()&&run(", self.js)
        self.assertIn("const aiHolds=()=>step===2&&aiLive()&&ai.job.bound", self.js)
        # Existing render approval and gate checks are untouched.
        self.assertIn("(!$('reviewGate').hidden&&!$('ack').checked)", self.js)
        self.assertIn("'flow/finish?ticket='", self.js)

    def test_reuse_and_new_file_protection(self):
        self.assertIn("if(analysis.reused){aiCancel(", self.js)
        self.assertIn("reuse='+(reused?1:0)", self.js)
        choose = self.js[self.js.index("function choose(") :]
        self.assertLess(choose.index("aiDrop()"), choose.index("file=f"))
        self.assertIn("if(origin!=='upload')aiDrop()", self.js)
        self.assertIn("!upload.reused", block(self.js, "function aiBindable("))

    def test_three_model_providers(self):
        self.assertIn(
            "const AI=labels({claude:'Claude Code · Opus 5.5',codex:'Codex · Astra 6.3',"
            "fable:'Claude Code · Fable 5.2'})",
            oneline(self.js),
        )
        self.assertIn(
            "aiModel=labels({claude:'Opus 5.5',codex:'Astra 6.3',fable:'Fable 5.2'})",
            oneline(self.js),
        )
        # Fable is served through Claude Code: same name and setup guidance.
        self.assertIn("aiGuides.fable=aiGuides.claude", self.js)
        self.assertIn("const aiName=p=>p==='codex'?'Codex':'Claude Code'", self.js)
        self.assertIn("<b>Fable 5.2</b>", self.html)

    def test_look_rows(self):
        ids = set(self.markup.ids)
        self.assertTrue(
            {"sceneLook", "lookMode", "lookFloor", "lookWalls", "lookLight", "lookLightText"} <= ids
        )
        self.assertRegex(self.html, r'id="sceneLook"[^>]*hidden')
        scene = read("scene.js")
        for row in ("'floor','lookFloor','Zemin'", "'walls','lookWalls','Duvar'", "'light','lookLight','Işık'"):
            self.assertIn(row, scene)
        # Default sends nothing; the wording follows whether a model is ready.
        self.assertIn("ready()?'Model seçsin':'Değiştirme'", scene)
        self.assertIn("if(Object.keys(look).length)values.look={...look}", scene)
        # Hidden for an older catalogue without "look"; swatches are validated hex only.
        self.assertIn("$('sceneLook').hidden=!cat", scene)
        self.assertIn("/^#?[0-9a-fA-F]{6}$/", scene)
        self.assertIn("catalog.lookSwatches", scene)
        self.assertIn("ready:aiReady", self.js)
        self.assertIn(".look-chips", self.css)

    def test_facade_and_opening_rows(self):
        ids = set(self.markup.ids)
        self.assertTrue({"lookFacade", "lookOpening", "lookCamera", "lookOpeningText"} <= ids)
        for row in ("lookOpening", "lookCamera", "lookOpeningText"):
            self.assertRegex(self.html, rf'id="{row}"[^>]*hidden')
        # Cephe sits with the other look rows, before the light and its detail line.
        order = [self.html.index(f'id="{i}"') for i in ("lookWalls", "lookFacade", "lookLight")]
        self.assertEqual(order, sorted(order))
        scene = read("scene.js")
        self.assertIn("['facade','lookFacade','Cephe']", oneline(scene))
        # Three swatches (roof, wall, accent) and the detail as a tooltip.
        self.assertIn("key==='facade'&&Array.isArray(tones)", scene)
        self.assertIn(".slice(0,3)", scene)
        self.assertIn("b.title=cat[key][value].detail", scene)
        # Opening: first chip like the look rows, then the catalogue builds; camera only when staged.
        self.assertIn("chipRow('lookOpening','Açılış',[['',auto,''],...builds]", scene)
        # The edited film (not in cameraFilms) has a build row but no camera row.
        self.assertIn("if(opening==='staged'&&camera)chipRow('lookCamera','Kamera'", scene)
        self.assertIn("$('lookCamera').hidden=!camera||opening!=='staged'", scene)
        self.assertIn("openingCatalog()?.cameraFilms", scene)
        self.assertIn("let opening='',openingCamera='auto'", scene)
        self.assertIn("openingCatalog().films.includes(kind)", scene)
        self.assertIn("return openingCamera==='auto'||!cameraFilm(matched?.kind??$('kind').value)?'staged':{build:'staged',camera:openingCamera}", scene)
        self.assertIn("if(chosen!=null)values.opening=chosen", scene)
        # Reset only with a new plan; kept across steps otherwise.
        begin = scene[scene.index("async begin(plan,uploaded,style='',about=null)"):scene.index("close(){")]
        self.assertIn("opening=''", begin)
        self.assertEqual(scene.count("opening=''"), 2)  # declaration and begin()
        self.assertIn(".facade{", self.css)
        # Preview summary and director facts name the facade and the opening in Turkish.
        review = block(self.js, "function review(")
        self.assertIn("line('Cephe',facade)", review)
        self.assertIn("line('Açılış',opening)", review)
        text = block(self.js, "function openingText(")
        self.assertIn("{opening} · {camera} kamerası", text)
        facts = block(self.js, "function dirFacts(")
        self.assertIn("add('Cephe',name('facade',look.facade))", facts)
        self.assertIn("add('Açılış',openingText(r.opening))", facts)
        self.assertIn("opening:res.opening", self.js)
        self.assertIn("!['look','opening','pack','pool','film','garden','without'].includes(k)", self.js)

    def test_pack_row_overrides_the_style_card(self):
        ids = set(self.markup.ids)
        self.assertTrue({"lookPack", "lookPackText"} <= ids)
        self.assertRegex(self.html, r'id="lookPack"[^>]*hidden')
        self.assertLess(self.html.index('id="lookPack"'), self.html.index('id="lookFloor"'))
        scene = read("scene.js")
        self.assertIn("for(const value of ['',...Object.keys(cat).filter(packName)])", scene)
        self.assertIn("b.append(node('span',value?packName(value):auto))", scene)
        self.assertIn("if(missing)b.append(node('small','model yok','missing'))", scene)
        self.assertIn("pick.classList.toggle('overridden'", scene)
        self.assertIn("mobilya tarzı kartı kullanılmaz", scene)
        self.assertIn("row.classList.toggle('overridden',overridden)", scene)
        self.assertIn("bu tarz mobilyada kullanılmaz", scene)
        self.assertIn("if(pack)values.pack=pack", scene)
        self.assertEqual(scene.count("pack=''"), 2)
        self.assertIn(".overridden", self.css)
        review = block(self.js, "function review(")
        self.assertIn("line('Mobilya grubu'", review)
        facts = block(self.js, "function dirFacts(")
        self.assertIn("add('Mobilya grubu'", facts)
        self.assertIn("pack:res.pack", self.js)

    def test_request_wizard_asks_one_question_per_screen(self):
        html = self.html
        starts = [html.index(f'data-wiz="{n}"') for n in range(1, 8)]
        self.assertEqual(starts, sorted(starts))
        steps = [html[a:b] for a, b in zip(starts, starts[1:] + [html.index('class="wiz-nav"')])]
        titles = ["Mobilya yerleşimi", "Mobilya grubu", "Doku ve tarz", "Dış cephe", "Çevre", "Işık"]
        for step, title in zip(steps, titles):
            self.assertIn(f'data-title="{title}"', step)
        # Each existing control lives on its own screen, in the owner's order.
        homes = {
            0: ("direction", "prefs", "floor", "extras"),
            1: ("lookPack", "lookPackText", "pickModel"),
            2: ("lookFloor", "lookWalls"),
            3: ("lookFacade",),
            4: ("pickGarden",),
            5: ("lookLight", "lookLightText"),
            6: ("prompt", "suggestions", "autoScene", "kind", "quality", "lookOpening", "lookCamera",
                "wizSummary", "aiWait", "directNote"),
        }
        for index, ids in homes.items():
            for i in ids:
                self.assertIn(f'id="{i}"', steps[index], i)
        # Only the first screen is open; the preview button waits for the last one.
        self.assertNotRegex(steps[0].split(">", 1)[0], r"\bhidden\b")
        for step in steps[1:]:
            self.assertRegex(step.split(">", 1)[0], r"\bhidden\b")
        self.assertRegex(html, r'id="preview"[^>]*hidden')
        self.assertIn(">Geri<", html)
        self.assertIn("Onayla ve devam", self.visible)
        self.assertIn("Önizlemeyi hazırla", self.visible)
        go = block(self.js, "function wizGo(")
        for line in (
            "$('wizNext').hidden=last",
            "$('preview').hidden=!last",
            "$('wizBack').hidden=at===0",
            "$('wizCount').textContent=(at+1)+' / '+steps.length",
            "scene.view(wizTabs[n])",
        ):
            self.assertIn(line, go)
        # A new plan starts at the first question; returning to the step keeps the place.
        self.assertIn("wiz=1", block(self.js, "function begin("))
        self.assertIn("wizGo(wiz,false)", block(self.js, "async function requestPage("))
        # Summary lines go back to their question; the request itself is untouched.
        paint = block(self.js, "function wizPaint(")
        self.assertIn("button('',()=>wizGo(n))", paint)
        self.assertNotIn("api(", paint)
        self.assertIn("const options=await scene.prepare()", self.js)
        scene = read("scene.js")
        self.assertIn("view(next){", scene)
        self.assertIn("picked(){", scene)
        self.assertIn("changed:wizChanged", self.js)
        for cls in (".wiz-nav", ".wiz-bar", ".wiz-summary", ".wiz-cards"):
            self.assertIn(cls, self.css)

    def test_wizard_stage_shows_sample_photos_and_finish_colours(self):
        self.assertRegex(self.html, r'id="stageSample"[^>]*hidden')
        self.assertIn("Örnek oda", self.visible)
        sample = block(self.js, "function wizSample(")
        for line in (
            "`room-${look.floor||'base'}-${look.walls||'base'}`",
            "'light-'+look.light:'room-base-base'",
            "'facade-'+(look.facade||'base')",
            "'pack-'+active",
            "'/catalog/model-'+matched.furnishing+'.webp'",
            "catalog.previews.includes(n)",
        ):
            self.assertIn(line, sample)
        # Only names listed by the server become image addresses; colours are plain hex.
        self.assertIn("/^#[0-9a-fA-F]{6}$/", block(self.js, "function planLook("))
        self.assertIn("look:planLook(finish)", block(self.js, "function planView("))
        # Çevre keeps the confirmed facade: garden photos, card thumbnails and preloading.
        scene = read("scene.js")
        self.assertIn("const name='env-'+(look.facade||'base')+'-'+id+(pool?'-pool':'')", scene)
        # "Havuz ekle" swaps in the same garden with the pool, and step 03 says whether it is built.
        self.assertIn("s.pool?'Var · giriş yolunun yanında':'Yok')",
                      oneline(block(self.js, "function review(")))
        self.assertIn("catalog.previews.includes(name)?'/catalog/preview/'+name+'.webp':null", scene)
        self.assertIn("tab==='environment'&&gardenPhoto(id)||", scene)
        self.assertIn("if(key==='environment')hero.querySelector('img')?.setAttribute('src',src(id))", scene)
        self.assertIn("const facade='env-'+(scene.picked().look.facade||'base')+'-'", block(self.js, "function wizPreload("))
        plan = read("plan.js")
        self.assertIn("/^#[0-9a-fA-F]{6}$/.test(v)", plan)
        self.assertIn("url(#'+prefix+'planks)'", plan)
        self.assertIn("stroke=\"${paint}\"", plan)

    def test_director_panel_and_contract(self):
        ids = set(self.markup.ids)
        self.assertTrue(
            {
                "director", "directorTitle", "directorBadge", "directorStage", "directorSteps",
                "directorEnd", "directorCompare", "directorRounds", "directorCancel",
                "directorLocal", "directNote",
            }
            <= ids
        )
        self.assertRegex(self.html, r'id="director"[^>]*hidden')
        self.assertRegex(self.html, r'id="directNote"[^>]*hidden')
        # Panel sits above the critique area on the preview step.
        self.assertLess(self.html.index('id="director"'), self.html.index('id="critique"'))
        for call in (
            "'ai/direct?provider='",
            "'&consent=1&ticket='",
            "source==='upload'?file:new Blob([])",
            "api('ai/direct/poll',{job:d.id,have:d.rounds.length})",
            "api('ai/direct/cancel',{job:d.id})",
            "fetch('/api/ai/direct/cancel'",
        ):
            self.assertIn(call, self.js)
        for stage in ("read", "build", "draft", "review", "fix", "done"):
            self.assertRegex(block(self.js, "const dirStages="), rf"\b{stage}:'")
        for text in ("Tarifi okudu ve sahneyi kurdu", "'Kareye baktı'", "' ve düzeltti'", "'Uygulanan'",
                     "'Uygulanmayan'", "'İlk kare'", "'Düzeltilmiş kare'", "'Yönetmen · {name}'"):
            self.assertIn(text, self.js)
        self.assertIn("Yerel önizlemeyle devam et", self.visible)
        # Round frames pass the same PNG data check as every other model image.
        self.assertIn("const dirImage=v=>pngData(v)||null", self.js)
        self.assertIn("image:dirImage(r?.image)", self.js)

    def test_director_adopts_like_a_normal_preview(self):
        finish = block(self.js, "function dirFinish(")
        self.assertIn("draft=p", finish)
        self.assertIn("draft.ticket=ticket", finish)
        # Interior previews reuse the director's last frame; other kinds sample frames as before.
        self.assertIn("draft.settings.kind==='interior'", finish)
        self.assertIn("else await sample(draft)", finish)
        self.assertIn("api('flow/frames',{ticket:current.ticket})", block(self.js, "async function sample("))
        # Without a ready model, the local path runs unchanged.
        self.assertIn("const dirAvailable=()=>director.supported&&aiReady()&&!!state?.blender", self.js)
        self.assertIn("if(directed&&!draft.issue){", self.js)
        # Approval waits for the director's preview; leaving the step cancels a live run.
        self.assertIn("locked||dirBlocking()||!state?.blender", self.js)
        self.assertIn("if(n!==3&&dirLive())dirCancel(", block(self.js, "function show("))
        poll = block(self.js, "async function dirPoll(")
        self.assertIn("++d.failures<4", poll)
        self.assertIn("director.job===d", poll)
        # An older Studio without the routes falls back to the local path.
        self.assertIn("director.supported=false", block(self.js, "async function dirStart("))

    def test_director_verdict_and_long_lines(self):
        render = block(self.js, "function dirRender(")
        # The model's own last-round text, not the server summary sentence.
        self.assertIn("[...d.rounds].reverse().find(x=>x.text)?.text", render)
        self.assertNotIn("r.summary", render)
        lst = block(self.js, "function dirList(")
        self.assertIn("li.title=l", lst)
        self.assertIn("node('span',l,'clamp')", lst)
        self.assertIn("-webkit-line-clamp:3", self.css)

    def test_director_film_round(self):
        for text in (
            "'Film karelerine baktı'+(r.applied.length?' ve düzeltti':'')",
            "'Düzeltmeden sonra · model bu karelere bakmadı'",
            "'Model filmin örnek karelerine baktı. Filmin tamamını kendin de izle.'",
            "tab(s.film?'Film':t('Tur {round}',{round:s.n})",
            "film:res.film===true",
        ):
            self.assertIn(text, oneline(self.js))
        # Caption "1 · Yürüyüş · kare 2 · 15,1 sn": Turkish comma, seconds left out when null.
        self.assertIn("f.seconds!=null?decimalText(f.seconds.toFixed(1))+' sn':''",
                      oneline(self.js))
        self.assertIn("seconds:Number.isFinite(f?.seconds)?f.seconds:null", self.js)
        # The final sheet passes the same PNG data-URI check as every round image.
        self.assertIn("image:dirImage(v.image)", block(self.js, "function dirFinal("))
        self.assertIn("final:dirFinal(r?.final)", self.js)
        self.assertIn("['review','direct','film'].includes(r?.stage)", self.js)
        # The first/corrected comparison and the interior preview use single frames, not sheets.
        self.assertIn("const dirStills=()=>dirShots().filter(s=>!s.film)", self.js)
        self.assertIn("const shots=dirStills()", block(self.js, "function dirFinish("))
        self.assertIn(".film-frames", self.css)

    def test_no_new_html_sinks(self):
        self.assertNotIn("innerHTML", read("scene.js"))
        self.assertEqual(self.js.count("innerHTML"), 1)

    def test_styles_exist_for_agent_ui(self):
        for cls in (
            ".ai-pick",
            ".ai-run",
            ".ai-stages",
            ".ai-proposal",
            ".source.model",
            ".badge.live",
            ".ai-wait",
            ".ai-login.quiet",
        ):
            self.assertIn(cls, self.css)


if __name__ == "__main__":
    unittest.main()
