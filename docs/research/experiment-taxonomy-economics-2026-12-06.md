---
topic: experiment-taxonomy-economics
tags: area:methodology, research
source_provenance: /research invocation from a side session of the /grill on the experiment mechanism (run 2 of 2; run 1 is experiment-data-capture-2026-12-06), 2026-12-06
status: open
audit: 2026-12-06 — 139 claims: 109 SUPPORTED, 25 PARTIAL, 2 UNSUPPORTED, 3 UNCHECKABLE
---

## Question

На экспериментах нужно собирать максимум сырых данных, для гипотез просто выбирать только, что нужно им. Потому что если собирать данные только для того, что хотим измерить, новые данные будут только в следующей итерации, а если замерять всё, даже на данный момент ненужное, при пост-анализе в "ненужных" данных может найтись что-то интересное. И пост-фактум через долгое время можно будет сравнить что-то, что на данный момент, например, не очевидно. Можно сделать скилл "experiment", например. И это полезно в любой работе, например в redrobot эксперименты с реальным роботом, или с алгоритмом в симуляции, или мелкая проба между двумя кандидатами, или просто надо проверить гипотезу. В music-intel-mcp, попробовать собрать данные реплеем, или попробовать конвеер, или для решения нужны данные по разнице подходов. В jarvis, нужно проверить работает ли скилл или прикрученный инструмент как надо, или сработает ли метод подключения куда-то. И все эти эксперименты нужны чисто для того, чтобы понять, стоил ли вкладываться в какой-то вариант, чинить, улучшать, заменить, рассматривать новый вариант, найти bottleneck или просто собрать данные в слепую, потому что для продвижения вперёд непонятно даже куда копать(а после эксперимента будет на чём основывать поиски и дальнейшие эксперименты). Поиск рычагов тоже. [...] Я бы сначала запустил исследование(я) по тому, что вообще нужно от экспериментов, какие они бывают, для чего, маленькие эксперименты, большие, дешёвые, дорогие. Список не законченный, дополни от себя по тому, что я подразумеваю. Вот полностью направление это исследовать, чтобы на грилл уже работать с данными, а не мнениями и идеями с потолка.

Asked: всё направление экспериментов; answering: какие эксперименты бывают и для чего, когда и сколько экспериментировать, как искать рычаги и узкие места малым числом прогонов, как копится знание из экспериментов — because сбор и хранение данных (сырьё против целевого замера, пост-анализ, сопоставимость) идут отдельным run 1 (`experiment-data-capture-2026-12-06`), а аппаратная методика (матрица случаев, порог выборки, root cause) и LLM-evals уже есть в `docs/research/`.

Sub-questions: Q1 — таксономия экспериментов по цели и форме (exploratory/confirmatory, pilot/feasibility, spike, screening, ablation, A/B, бенчмарк, smoke/canary, characterization) и что каждому классу нужно; Q2 — экономика: когда эксперимент стоит проводить и сколько строгости в него вкладывать (VoI, цена и обратимость, дешёвые пробы сначала, timebox, правила остановки); Q3 — поиск рычагов и узких мест малым числом прогонов (screening designs, критика OFAT, анализ чувствительности, профилирование и теория ограничений); Q4 — накопление знания из экспериментов (реестры, отрицательные результаты, почему журналы не приживаются, мета-анализ).

Домены у каждой находки — тег в конце claim: `[dom: robot]` — дорогие прогоны на реальном роботе; `[dom: sim]` — симуляция/RL; `[dom: pipe]` — конвейеры данных и программы; `[dom: agent]` — проверки скиллов и инструментов LLM-агента; `[dom: all]` — применимо везде.

**Что добавляет к ведущим отчётам.** `hardware-experiment-methodology-2026-07-28.md` отвечает, *как* провести аппаратный эксперимент честно (матрица случаев до прогона, ожидаемый исход у ячейки, порог выборки, опровергающие случаи перед root cause). `llm-eval-methodology-2026-07-27.md` — как мерить стохастическую LLM-систему (pass^k, двусторонний набор, неблокирующий отчёт). `scientific-method-2026-07-28.md` уже покрыл выбор *следующего* эксперимента по EIG, смещение досрочной остановки (Bassler), A/A, SRM, закон Туаймана, базовые ставки успеха. Этот отчёт их темы не переисследует и добавляет четыре вещи, которых там нет: классы экспериментов по решению, которому они служат; экономику — ставить ли эксперимент вообще (VoI, обратимость, timebox), что отличается от EIG (выбор *между* кандидатами в эксперименты); бюджеты прогонов методов поиска рычагов; и как знание переживает отдельный эксперимент.

## Summary

**Ответ одной строкой:** эксперимент определяется решением, которое он обслуживает, а не формой; от решения зависят и класс, и нужная строгость, и бюджет, и то, что записывать. VoI ценит наблюдение только через решение, которое оно питает, так что без решения в поле зрения одношаговая мерка ему ничего не даёт — но одношаговая мерка может занижать ценность серии, поэтому «слепая разведка» может быть защитима как первый шаг серии, а не как сбор ради сбора; прямо это ни один прочитанный источник не проверял [C229], [C236], [C240].

**Q1 — классы.** Справочник NIST делит дизайны по цели на comparative, screening, response-surface и regression и прямо говорит, что выбор дизайна зависит от цели и числа факторов, а цели пишутся и приоритизируются до выбора факторов [C102], [C108], [C109]. Из прочитанного собирается карта «цель → класс»: вкладываться ли — feasibility/pilot или spike с таймбоксом; сравнить/заменить — comparative или A/B; найти рычаг/узкое место — screening или ablation; улучшить/настроить — response surface; «работает ли вообще» — smoke или spike; выкатка в живую среду — canary; проверить гипотезу — confirmatory; непонятно, куда копать — exploratory [C150]. Строгость по классам различается: smoke — бинарное go/no-go без статистики, canary — определение допустимого поведения по каждой метрике (слишком строгое даёт ложные срабатывания), confirmatory — заранее заданный дизайн и гипотезы, spike — результат это знание, код не держат производственной дисциплины, exploratory — открытый поиск, итог — гипотезы [C151]. Три предупреждения из источников: пилот не годится для оценки величины эффекта — малая выборка шумит в обе стороны [C117], [C147]; большая часть эмпирической ML-работы подаётся как confirmatory, будучи exploratory [C130]; сама дихотомия — упрощение, и есть сильная позиция, что лучше подробно описывать цель исследования, чем вешать ярлык [C132], [C148]. Код spike'а, попавший в прод, имеет тенденцию оставаться [C149]. NIST рекомендует серию малых экспериментов вместо одного большого и требует сохранять все сырые данные, а не только средние [C111], [C112].

**Q2 — когда и сколько.** Эксперимент оправдан, когда его исход может изменить ожидающее решение на величину больше его цены; EVPI — верхняя граница трат, EVSI сравнивается с ценой следующего наблюдения, и остановка рациональна, когда даже полная информация не окупила бы сбор [C223], [C224], [C225], [C226], [C229]. Хаббард (через вторичный источник) сообщает «инверсию измерений»: усилие на замеры уходит в переменные с почти нулевой ценностью информации, а ценные не мерят вовсе [C211], [C212], [C213]; совет — несколько наблюдений, затем пересчёт ценности [C215]. Против: в здравоохранении применение VoI на практике остаётся ограниченным [C231], [C232], а в задаче выбора с повторными замерами одношаговый VoI сильно занижает ценность информации, и последовательность замеров выходит хуже [C236]. Строгость по цене и обратимости: Безос делит решения на необратимые (медленно, тщательно) и обратимые (быстро, малой группой) и называет тяжёлый процесс на обратимых решениях причиной недоэкспериментирования [C201], [C202], [C203]; против — обратимость со временем дорожает, когда на выбор опирается всё больше [C233]. Toyota set-based: держать несколько вариантов, доказывать осуществимость до коммита, сужать постепенно [C205], [C206], [C207]; цена — удержание альтернатив, поэтому применять там, где риск выше всего [C234], [C235]. Когда VoI не посчитать, таймбокс (spike, appetite, circuit breaker) — дешёвая замена: он ограничивает цену заранее и делает остановку поведением по умолчанию, но ценность не оценивает [C239]. Цена эксперимента зависит от домена: для организаций с опытом в софте и статистике онлайн-эксперимент дёшев, вплоть до пренебрежимого, по сравнению с физическим [C230]; по аналогии с решениями (источники говорят о решениях, не о строгости экспериментов) строгость для прогона агента и робот-дня должна различаться [C237].

**Q3 — рычаги и узкие места.** При пяти и более факторах NIST велит начинать с screening-дизайна, даже если цель — модель поверхности отклика [C302], [C305]. Бюджеты: Plackett–Burman — 11 факторов за 12 прогонов, Resolution III — около k+1 прогонов, definitive screening — 2k+1; это помещается в бюджет реального робота [C306], [C307], [C308], [C322]. Цена — алиасинг главных эффектов с взаимодействиями и опора на принцип иерархии эффектов [C304], [C340]. OFAT требует больше прогонов на ту же точность и не видит взаимодействий [C310], [C311], но может быть эффективнее дробных факторных планов, когда прогонов мало, цель — улучшение, а не модель, шум мал против эффектов, а эффекты аддитивны и независимы [C312]. В симуляторе: большинство опубликованных анализов чувствительности двигают по одному фактору и не исследуют пространство входов [C315], [C317]; Morris стоит r(k+1) прогонов, Sobol — N(k+2), что подходит симуляции и конвейерам, а не железу [C319], [C320], [C322]; суррогатные модели снижают цену Sobol [C343]. В софте: доля времени в профиле не говорит, что ускорение этого места улучшит итог [C323]; Coz ставит эксперимент — виртуально ускоряет строку — и находил улучшения 9–68 % малыми правками, но требует объявленной метрики прогресса и видит только on-CPU [C324], [C325], [C327], [C342]. USE (утилизация/насыщение/ошибки по каждому ресурсу) не требует экспериментов вовсе и годится как дешёвая первичная сортировка, но не доказывает, что снятие насыщения сдвинет итог [C329], [C331], [C335]. Теория ограничений: ограничений мало, после снятия узкое место перемещается, а усилия вне ограничения, как и оптимизация по доле времени в профиле, могут пропасть впустую [C336], [C337], [C339].

**Q4 — накопление.** Booking.com хранит все прошлые эксперименты, включая провалы, в одном поисковом репозитории с гипотезами рядом и считает это стоящим, несмотря на цену [C401], [C402], [C403]; но вопрос «что мы узнали по теме X за год» репозиторий не тянет, а теги оказались неподдерживаемыми [C404], [C405]. Та же слабость у лабораторных журналов: прошлую работу ищут по дате и имени файла, а не по теме [C421], [C429]. Ни один ELN не стал «ключевым игроком»; пробовавшие возвращались к Word, студентам они виделись лишней нагрузкой [C415], [C418], [C419]; контрпример — институциональная лицензия дала 829 пользователей, но удержание осталось открытой проблемой [C441]. В прочитанных случаях журнал держался, где его читал или требовал кто-то вне автора, либо где запись — побочный продукт платформы, и не приживался, где он — дополнительная работа автора; это узор по четырём эпизодам, не измеренное правило [C430]. Отрицательные результаты: в одной выборке registered reports (запись *до* исхода) не подтвердились 61 % гипотез против оценки 5–20 % в обычной литературе [C433], [C434], с оговоркой о смещённой выборке [C435] — по аналогии журнал, заполняемый задним числом, рискует недозаписать нули [C436]. Корпус прошлых экспериментов даёт приоры: распределения эффектов центрированы около нуля с широким разбросом [C407], [C408]; при тяжёлых хвостах выгоднее много маломощных тестов [C410]; но общий приор предполагает однородность экспериментов, которая часто нарушается [C437], [C438]. Без накопленной записи новые люди повторяют те же тесты с тем же выводом [C440].

**Что это значит для механизма** (inference, решается на /grill): (1) у эксперимента первым полем идёт решение, которое он может изменить, и класс по карте [C150]; строгость берётся из класса, а не одна на всех [C151], [C237]. (2) «Стоит ли» — вопрос о том, может ли исход сдвинуть решение дороже цены; когда не посчитать — таймбокс с остановкой по умолчанию [C238], [C239]. (3) Поиск рычагов — screening на железе, Morris/Sobol в симуляции, USE→Coz в программах; OFAT — только при немногих прогонах, малом шуме и аддитивных эффектах [C322], [C312], [C335]. (4) Запись создаётся до исхода, нули сохраняются, запись — побочный продукт прогона; известное слабое место — поиск по теме [C436], [C430], [C429]. По домену агента (проверки скиллов/инструментов) прочитанные источники дают только smoke/spike и ablation — методик screening для него не найдено (Open questions). Что источники говорят о «собирать всё»: инверсия Хаббарда — про то, куда тратится *усилие* замера, а не про цену пассивной записи лишних каналов; это вопрос run 1 [C241].

## Findings

### Q1 — Таксономия экспериментов по цели и форме — answered with a gap

- **C102** [quoted] NIST names four broad categories of experimental design by objective: comparative, screening, response-surface modeling, regression modeling [dom: all] — "described four broad categories of experimental designs, with various" — [S1], 5.3.1 What are the objectives?
- **C103** [quoted] NIST comparative experiment = gather data to decide between two or more alternatives (e.g. is a new catalyst an improvement over the existing one) [dom: all] — "A common use is planning an experiment to gather data to make a decision" — [S2], 5.1.2 Choosing Between Alternatives
- **C104** [quoted] NIST distinguishes choosing between alternatives with narrow scope, suitable for an initial comparison, from choosing with broad scope, suitable for a confirmatory comparison [dom: all] — "for a confirmatory comparison" — [S1], 5.3.1, comparative designs
- **C105** [quoted] NIST screening experiment = cheaply find the few factors that matter among many; also a first step before response-surface modeling (purpose: find a lever / bottleneck) [dom: all] — "Screening experiments are an efficient way, with a minimal number of" — [S2], 5.1.2 Selecting the Key Factors (Screening Experiments)
- **C106** [quoted] NIST says response-surface designs are used to find improved or optimal process settings, troubleshoot process problems and weak points, and make a product or process more robust [dom: all] — "Find improved or optimal process settings" — [S3], 5.3.3 Experimental Design Objectives, RSM
- **C108** [quoted] NIST: design choice depends on the objective and on the number of factors [dom: all] — "The choice of an experimental design depends on the objectives of" — [S3], 5.3.3 intro
- **C109** [quoted] NIST says objectives should be written down and prioritized by the team before choosing factors and design [dom: all] — "All of the objectives should be written down, even the" — [S1], 5.3.1
- **C111** [quoted] NIST record-keeping checklist: check gauges first, preserve all raw data not only averages, record everything that happens [dom: all] — "Preserve all the raw data--do not keep only summary averages!" — [S4], 5.1.3 practical considerations checklist
- **C112** [quoted] NIST recommends a sequence of small experiments over one big one, each stage informing the next (sequential/iterative experimentation) [dom: all] — "Planning to do a sequence of small experiments is often better than" — [S4], 5.1.3 The Sequential or Iterative Approach to DOE
- **C113** [quoted] Eldridge et al. define a feasibility study by its purpose: can it be done, should we proceed, and how (maps to: decide whether to invest in an option) [dom: all] — "A feasibility study asks whether something can be done, should we proceed with it, and if so, how." — [S5], Abstract
- **C114** [quoted] Eldridge et al. define a pilot study by a design feature: the future study, or part of it, is run at smaller scale [dom: all] — "in a pilot study a future study, or part of a future study, is conducted on a smaller scale" — [S5], Abstract
- **C115** [quoted] In the Eldridge framework pilots are a subset of feasibility studies, not a separate category (the Delphi/consensus process rejected mutually exclusive definitions) [dom: all] — "pilot studies are a subset of feasibility studies" — [S5], Abstract / Results
- **C117** [quoted] Eldridge et al. note that pilot and feasibility studies are recommended not to focus on effectiveness, though many reviewed studies did [dom: all] — "pilot and feasibility studies should not be focusing on effectiveness" — [S5], Results, review of 27 studies
- **C118** [quoted] Eldridge et al. advise choosing the type of feasibility study by the major open uncertainties, and say a full pilot, or even running the intervention, may be unnecessary [dom: all] — "investigators should pay close attention to the major uncertainties that exist in relation to trial or intervention" — [S5], Discussion
- **C120** [quoted] Shore defines a spike as a small technical experiment to answer a question, e.g. a ten-minute check of how a language behaves (maps to: check a tool/integration works) [dom: agent] — "It's a small experiment to research the answer to a problem." — [S6], About Spikes
- **C121** [quoted] Shore: the deliverable of a spike is knowledge, not code; spike code is not held to production discipline and is usually thrown away or kept only as documentation [dom: all] — "not to produce the code that solves it" — [S6], Questions, "Should we really throw away the code"
- **C124** [quoted] Shore: most spikes are done on the spur of the moment, and iteration slack absorbs the cost if one takes more than a few minutes; when a story cannot be estimated without research, a separately estimated spike story is created [dom: all] — "Sometimes, you won't be able to estimate a story at all until you've done your research" — [S6], Scheduling Spikes
- **C126** [quoted] Kent Beck (quoted on c2): spikes fit when the limit is knowledge, not time [dom: all] — "Spikes are good when you are knowledge-limited, not time-limited." — [S7], Kent Beck comment
- **C127** [quoted] Herrmann et al. define confirmatory research as testing preexisting hypotheses with a structured, predefined design, a priori hypotheses and often statistical analysis [dom: all] — "Typically, this involves a structured and predefined research design, a priori hypotheses, and often statistical analyses to draw conclusive inferences." — [S8], Sec. on exploratory vs confirmatory research
- **C128** [quoted] Herrmann et al. define exploratory research as open-ended work to gain insight in a little-known area, ending in hypotheses for later testing (maps to: blind exploration when it is unclear where to dig) [dom: all] — "exploratory research is an open-ended approach that aims to gain insight and understanding in a new or unexplored area" — [S8], same section
- **C129** [quoted] Herrmann et al., citing Tukey 1980, hold that both exploratory and confirmatory research are needed [dom: sim] — "both exploratory and confirmatory research are needed in ML" — [S8], same section
- **C130** [quoted] Herrmann et al. argue most empirical ML work is presented as confirmatory but is epistemically exploratory (risk: reporting an exploratory benchmark win as a confirmed result) [dom: sim] — "we argue most current empirical machine learning research is fashioned as confirmatory research while it should rather be considered exploratory" — [S8], Abstract
- **C132** [quoted] Herrmann et al. (citing Wagenmakers et al. 2012 and others) say the exploratory/confirmatory split is itself a simplification: empirical work sits on a continuum between the two ideals [dom: all] — "it is itself an oversimplifying dichotomy" — [S8], Appendix, The exploratory-confirmatory research continuum
- **C133** [snippet] Wagenmakers et al. 2012 propose separating confirmatory (hypothesis-testing) from exploratory (hypothesis-generating) work via preregistration; significance tests are valid only for analyses specified in advance, other analyses labelled exploratory [dom: all] — "standard significance tests are valid only for analyses specified in advance, and other analyses can be carried out but these should be labeled exploratory" — [S9], search snippet (secondary description; paper not read)
- **C134** [quoted] An ablation study removes one component and measures the system's resulting performance, to attribute contribution to that component (maps to: find a lever, decide what to drop or replace) [dom: sim] — "aims to determine the contribution of a component to an AI system by removing the component, and then analyzing the resultant performance of the system" — [S10], lead section
- **C135** [quoted] Precondition: ablation needs a system that degrades gracefully, i.e. still runs with a component missing [dom: all] — "the system must continue to function even when certain components are missing or degraded" — [S10], lead section
- **C137** [quoted] Wikipedia lists robot control among systems ablation has been used to test [dom: robot] — "robot control" — [S10], lead section, final sentence of 3rd paragraph
- **C138** [quoted] Google SRE defines canarying as a partial, time-limited deployment of a change plus its evaluation, to decide whether to continue the rollout (maps to: check a change works in the real environment before full exposure) [dom: pipe] — "as a partial and time-limited deployment of a change in a service and its evaluation" — [S11], What Is Release Engineering / canarying definition
- **C140** [quoted] The SRE workbook frames a canary as an A/B comparison of a small canary slice against the control remainder [dom: pipe] — "Canarying is effectively an A/B testing process." — [S11], same paragraph
- **C142** [quoted] The SRE workbook: simple metrics give fast signal, others need longer duration or a larger canary population (rigor scales with metric) [dom: pipe] — "We can evaluate trivial metrics like query success quickly, but other metrics (such as queue depth) may need more time" — [S11], Choosing a Canary Population and Duration
- **C143** [quoted] The SRE workbook says acceptable behaviour must be defined for each canary metric, and warns that a definition set too strictly yields many false positives [dom: pipe] — "If the idea of acceptable behavior is overly strict, we will get lots of false positives" — [S11], Selecting and Evaluating Metrics
- **C145** [quoted] Wikipedia: a smoke test's purpose is a go/no-go gate, telling whether the thing is too broken to be worth further testing (maps to: check a tool/integration works) [dom: agent] — "The process of smoke testing aims to determine whether the application is so badly broken as to make further immediate testing unnecessary." — [S12], lead section, 2nd paragraph
- **C146** [quoted] Wikipedia's example smoke-test questions are binary existence checks such as whether the program runs at all (low rigor, no statistics) [dom: agent] — "does the program run?" — [S12], lead section, 2nd paragraph
- **C147** [quoted] A PMC review of pilot studies warns that a small pilot's effect-size estimate is noisy in both directions, so powering the main study from it misleads [dom: all] — "more likely than not to either overestimate or underestimate the true effect size" — [S13], body, Kraemer discussion
- **C148** [quoted] Jacobucci 2022 argues the confirmatory/exploratory labels conflate research practices with modeling, and that recasting them as a continuum creates more problems; he proposes describing study goals in detail instead [dom: all] — "this dichotomous distinction is better represented as a continuum, this only creates additional problems" — [S14], Abstract
- **C149** [quoted] Atwood, quoting Glass's prototype laws: throwaway code that reaches production tends to stay (risk to the spike's throw-it-away rule) [dom: all] — "Once in production a prototype will never die" — [S15], list of prototype laws
- **C150** [inference] Purpose-to-class map from the sources: invest decision = feasibility/pilot or timeboxed spike; compare/replace = comparative or A/B; find lever/bottleneck = screening or ablation; improve/tune = response surface; works-at-all check = smoke test or spike; real-traffic rollout check = canary; hypothesis test = confirmatory; unclear where to dig = exploratory [dom: all] — from [C103], [C105], [C106], [C113], [C120], [C128], [C127], [C134], [C138], [C145]
- **C151** [inference] Rigor differs by class in the sources read: a smoke test is a binary go/no-go with no statistics, a canary needs a per-metric definition of acceptable behaviour, which yields false positives if set too strictly, a confirmatory study needs a predefined design and a priori hypotheses, a spike delivers knowledge and is exempt from production discipline, and exploratory work is open-ended and ends in hypotheses [dom: all] — from [C121], [C127], [C128], [C143], [C146]

### Q2 — Экономика: когда ставить эксперимент и сколько строгости — answered with a gap

- **C201** [quoted] Bezos (2015 letter) splits decisions into irreversible one-way doors (Type 1), to be made slowly with deliberation, and reversible two-way doors (Type 2) [dom: all] — "Some decisions are consequential and irreversible or nearly irreversible – one-way doors – and these decisions must be made methodically, carefully, slowly, with great deliberation and consultation." — [S16], Amazon 2015 shareholder letter (SEC exhibit 99.1), "one-size-fits-all decision making" paragraph
- **C202** [quoted] Type 2 (reversible) decisions should be made quickly by individuals or small groups, since a bad one can be undone [dom: all] — "Type 2 decisions can and should be made quickly by high judgment individuals or small groups." — [S16], same paragraph
- **C203** [quoted] Bezos names applying the heavy Type 1 process to Type 2 decisions as a cause of under-experimentation [dom: all] — "The end result of this is slowness, unthoughtful risk aversion, failure to experiment sufficiently, and consequently diminished invention." — [S16], same paragraph
- **C205** [quoted] Sobek, Ward and Liker (1999) state three SBCE principles; the third is to establish feasibility before committing, narrowing sets gradually [dom: all] — "(3) Establish feasibility before commitment: (i) Narrow sets gradually while increasing detail (ii) Stay within sets once committed (iii) Control by managing uncertainty at process gates" — [S17], Design Science vol 6 (2020), doi 10.1017/dsj.2020.16, SBCE principles section
- **C206** [quoted] The first SBCE principle is mapping the design space by designing multiple alternatives and communicating sets [dom: all] — "(1) Map the design space. (Define feasible regions. Explore trade-offs by designing multiple alternatives. Communicate sets of possibilities.)" — [S17], review's summary of Sobek et al. 1999
- **C207** [quoted] SBCE delays commitment in order to learn by experimentation (extensive prototyping) before eliminating infeasible designs [dom: robot] — "SBCE delays decisions to learn by experimentation (extensive prototyping) and additionally front-load the design/development (reuse/recycling of existing knowledge) before narrowing the design space by elimination of unfeasible designs" — [S17], review, characteristics of SBCE
- **C209** [quoted] The review reports that intersecting options across functional views is perceived as complex and difficult (a cost of the set-based approach) [dom: all] — "Overlapping the range options from many different views is generally perceived as complex and difficult to achieve" — [S17], review, integration section
- **C210** [quoted] Hubbard's AIE loop: compute information value per variable, measure only where it is high, and skip straight to deciding when no remaining variable's information value justifies its measurement cost [dom: all] — "If no remaining variables have enough information value to justify the cost of measuring them, skip to step 5.)" — [S18], Applied Information Economics, 5 steps
- **C211** [quoted] Hubbard's "Measurement Inversion": the economic value of measuring a variable is usually inversely proportional to the attention it gets [dom: all] — "In a business case, the economic value of measuring a variable is usually inversely proportional to how much measurement attention it usually gets." — [S18], measurement inversion quote
- **C212** [quoted] Across ~20 IT business cases of 40–80 variables, most variables had zero information value and the high-value ones were ones clients had never measured [dom: all] — "The vast majority of variables had an information value of zero… * The variables that had high information values were routinely those that the client had never measured" — [S18], measurement inversion quote (Hubbard, quoted in review)
- **C213** [quoted] Hubbard reports clients spent most measurement effort on variables with very low or zero information value, and saw the same in R&D and other domains across another 40 projects [dom: all] — "The variables that clients [spent] the most time measuring were usually those with a very low (even zero) information value" — [S18], measurement inversion quote
- **C214** [quoted] EVPI is an upper bound on what to spend reducing uncertainty; real measurements are imperfect, so spend much less [dom: all] — "This means that we shouldn’t spend more than $337,000 to reduce our uncertainty about how many units will be sold as a result of the campaign. And in fact, we should probably spend much less than $337,000, because no measurement we make will give us perfect information." — [S18], EVPI worked example
- **C215** [quoted] Hubbard's advice is iterative measurement: take a few observations, then recompute information value [dom: all] — "Be iterative . Start with just a few observations, and then recalculate the information value." — [S18], measurement tips
- **C216** [quoted] Hubbard: you need less data than you think [dom: all] — "You need less data than you think." — [S18], Basic Ideas
- **C218** [quoted] An XP spike is a minimal throwaway program aimed at one problem, ignoring all other concerns [dom: all] — "Build the spike to only addresses the problem under examination and ignore all other concerns. Most spikes are not good enough to keep, so expect to throw it away." — [S19], XP Rules, Spike solution (Don Wells, 1999)
- **C219** [quoted] A spike's purpose is risk reduction or a better estimate, and it is bounded: a pair for a week or two [dom: all] — "The goal is reducing the risk of a technical problem or increase the reliability of a user story's estimate. When a technical difficulty threatens to hold up the system's development put a pair of developers on the problem for a week or two and reduce the potential risk." — [S19], same page
- **C220** [quoted] Shape Up's appetite inverts estimation: the time budget is fixed first and the design must fit it [dom: all] — "An appetite is completely different from an estimate. Estimates start with a design and end with a number. Appetites start with a number and end with a design." — [S20], Ch. 3 Set Boundaries, "Fixed time, variable scope"
- **C221** [quoted] The appetite also bounds how much research is worth doing; without a clear pain point the team walks away [dom: all] — "Our appetite can also tell us how much research is worthwhile. If it’s not critical now and we can’t get our hands around the problem, we’ll walk away from it and work on something else." — [S20], Ch. 3, narrowing the problem
- **C222** [quoted] Shape Up's circuit breaker cancels by default work that overruns its cycle rather than extending it [dom: all] — "Circuit breaker A risk management technique: Cancel projects that don’t ship in one cycle by default instead of extending them by default." — [S20], glossary (rendered on same page)
- **C223** [quoted] Value-of-information analysis (citing Howard 1966) reframes the question from relevance of the next observation to whether it would change the decision [dom: all] — "Rather than asking “Is the next document relevant?”, VOI analysis asks “Will the next document change our decision?” ( Howard, 1966 ; Claxton, 1999 )" — [S21], Fletcher & Stevenson 2026, §2 background
- **C224** [quoted] EVPI bounds the maximum benefit any evidence could give; EVSI is the expected gain of one realistic observation [dom: all] — "It bounds the maximum benefit any evidence could provide. The Expected Value of Sample Information (EVSI) quantifies the expected g" — [S21], §2 background (quote cut at page text boundary)
- **C225** [quoted] Comparing EVSI with the cost of the next observation gives a stopping rule: continue only while expected decision improvement exceeds cost [dom: all] — "Comparing EVSI to screening cost yields a principled stopping rule: continue only when the expected improvement in decision quality exceeds the cost of obtaining it." — [S21], §2, before §2.1
- **C226** [quoted] Stopping is rational once even perfect information would not justify the cost of gathering more [dom: all] — "The key insight is that stopping becomes rational when even perfect information would not justify the screening expense." — [S21], §3, "Value of information as stopping criterion"
- **C229** [quoted] Fletcher and Stevenson's VoI stopping approach assumes the screened evidence informs a decision that has consequences, and that each examination has a cost [dom: all] — "Our approach assumes that documents are screened to inform a decision, that the decision has consequences, and that examining documents incurs a cost." — [S21], §2 related work
- **C230** [quoted] Larsen et al. (with Kohavi; The American Statistician 2023) state that, compared with physical controlled experiments (agriculture, manufacturing, pharmaceutical development), the cost of designing and running an online controlled experiment is low, even negligible, for organizations with expertise in software development and statistics [dom: all] — "the cost incurred to design and run an OCE is low, even negligible for organizations with expertise in software development and statistics" — [S22], arXiv 2212.11366v5 PDF, introduction
- **C231** [quoted] Tuffaha et al. report that in health care, where VoI analysis is used to compare the benefits and costs of research, its application in practice remains limited [dom: all] — "Nevertheless, the application of this approach in practice remains limited." — [S23], Tuffaha et al., MDM Policy & Practice 2018, abstract
- **C232** [quoted] Systematic reviews of economic evaluations to 2013 found only four studies reporting EVSI and ENBS [dom: all] — "only four studies had reported EVSI and ENBS in their results." — [S23], introduction
- **C233** [quoted] A practitioner essay argues a two-way door is an option whose exercise price only rises as others build on the choice, so reversibility decays over time [dom: all] — "You aren’t holding an option with a fixed exercise price. You are holding an option whose strike only ever goes up." — [S24], "Two-way doors sometimes lock behind you", Jul 27 2026 (blog, commentary)
- **C234** [quoted] The 2020 SBD review warns that carrying multiple alternatives far into development has costs that could be detrimental [dom: robot] — "However, the additional costs incurred by supporting multiple alternatives long into the development process could be detrimental." — [S17], review, before Ward & Sobek 2014 strategy discussion
- **C235** [snippet] SAFe says set-based design pays off under high technical innovation, market variability or fixed deadlines, and recommends applying it only where risk is highest to contain the cost of alternatives [dom: all] — "more cost-efficient overall if there's a high degree of technological innovation, variability in market or customer conditions, or fixed deadlines" — [S25], search snippet; page blocked (Cloudflare)
- **C236** [quoted] In a selection problem with real-valued items where each item can be measured more than once, myopic (one-step) VoI estimates can badly underestimate the value of information, so often no single measurement looks worth its cost and the measurement sequence is inferior [dom: all] — "the myopic VOI estimate can be shown to badly underestimate the value of information. This can lead to inferior measurement sequences, due to the fact that in many cases no measurement is seen to have a VOI estimate greater than its cost" — [S26], Tolpin and Shimony, Semi-Myopic Sensing Plans, introduction
- **C237** [inference] By analogy from decisions to experiments (the sources speak of decisions, not of experiment rigor): reversible choices warrant a quick decision by a small group and irreversible ones deliberation, heavy process on reversible choices leads to under-experimentation, and the cost of running an experiment differs by domain (low online for software-and-statistics organisations, higher for physical experiments) — so rigor plausibly scales with irreversibility and cost per run, with reversibility re-checked as others build on a choice [dom: all] — from [C201], [C202], [C203], [C230], [C233]
- **C238** [inference] Whether to run an experiment at all is decided by whether its result could change a pending decision by more than it costs; Hubbard's measurement inversion is effort spent on variables whose measurement would not change the decision, and one-step VoI can understate the value of a sequence of probes (shown for a selection problem) [dom: all] — from [C210], [C211], [C223], [C225], [C236]
- **C239** [inference] A timebox (spike, appetite, circuit breaker) caps the cost of a probe up front and makes stopping the default; it bounds the cost side of the VoI comparison without estimating the value side, so it is a cheap substitute where the value cannot be computed, not an equivalent of VoI [dom: all] — from [C219], [C220], [C221], [C222]
- **C240** [inference] The VoI approach read values evidence only through a decision it informs (C229), so one-step VoI gives an observation with no decision in view nothing; yet one-step VoI can understate the value of a sequence of measurements (C236) and NIST recommends a sequence of small experiments (C112); so blind exploration may be defensible as the first step of a sequence aimed at future decisions, not as measurement with no decision in view — no source read tests this directly [dom: all] — from [C229], [C236], [C112]
- **C241** [inference] Hubbard's measurement-inversion evidence concerns where measurement effort was spent (C211, C213); none of the Q2 sources address the cost of passively capturing extra data channels, so they neither support nor refute capturing everything, which is the separate data-capture run's question [dom: all] — from [C211], [C213]

### Q3 — Поиск рычагов и узких мест малым числом прогонов — answered with a gap

- **C302** [quoted] NIST's design-selection table: with 5 or more factors, screen first using a fractional factorial or Plackett-Burman design before response-surface work. [dom: all] — "5 or more Randomized block design Fractional factorial or Plackett-Burman Screen first to reduce number of factors" — [S3], 5.3.3, Table 3.1
- **C303** [quoted] NIST advises planning fewer runs than the budget allows, keeping some for center points (curvature check) and for redoing runs that go wrong. [dom: robot] — "It is a good idea to choose a design that requires somewhat fewer runs than the budget permits, so that center point runs can be added to check for curvature in a 2-level screening design and backup resources are available to redo runs that have processing mishaps." — [S3], 5.3.3, last paragraph
- **C304** [quoted] Screening designs target main effects and rest on the assumption that interactions are an order of magnitude less important (effect hierarchy). [dom: all] — "we refer to a design as a screening design if its primary purpose is to identify significant main effects, rather than interaction effects, the latter being assumed an order of magnitude less important." — [S27], 5.3.3.4.6
- **C305** [quoted] Even when the end goal is a response-surface model, the first experiment with many factors should be a screening design. [dom: all] — "Even when the experimental goal is to eventually fit a response surface model (an RSM analysis), the first experiment should be a screening design when there are many factors to consider." — [S27], 5.3.3.4.6
- **C306** [quoted] Plackett-Burman designs screen up to 11 factors in 12 runs, at the price that main effects are heavily confounded with two-factor interactions. [dom: robot] — "in a PB design, main effects are, in general, heavily confounded with two-factor interactions. The PB design in 12 runs, for example, may be used for an experiment containing up to 11 factors." — [S28], 5.3.3.5
- **C307** [quoted] Resolution III two-level fractional factorials screen 15 factors in 16 runs and 31 factors in 32 runs (run count ~ factors+1), small enough for a real-robot budget. [dom: robot] — "11 2III11-7 16 15 2III15-11 16 31 2III31-26 32" — [S29], 5.3.3.4.7, Table 3.17 (factors, design, runs)
- **C308** [quoted] Phoa and Lin (2015), describing Jones and Nachtsheim's (2011) definitive screening designs: three-level designs needing 2m+1 runs for m factors, with all main effects orthogonal to other main effects, to quadratic effects and to two-factor interactions. [dom: robot] — "the number of required runs is N = 2m + 1, so they is saturated for estimating the intercept, m main effects and m quadratic effects; all main effects are orthogonal to other main effects, all quadratic effects and all two-factor interactions" — [S30], Phoa and Lin, Statistica Sinica 25 (2015), Sec. 1; original Jones & Nachtsheim 2011 not read
- **C310** [quoted] OFAT needs more runs for the same precision, cannot estimate interactions, and can miss optimal factor settings (secondary source citing Czitrom 1999). [dom: all] — "Reasons for disfavoring OFAT include: OFAT requires more runs for the same precision in effect estimation OFAT cannot estimate interactions OFAT can miss optimal settings of factors." — [S31], body, list after 3rd paragraph (stub article, rev 1166766862; ref [5] = Czitrom, Am. Statistician 53(2):126-131, 1999)
- **C311** [quoted] OFAT has no run-count advantage over a Plackett-Burman design, which varies all factors at once and so gives generally greater precision. [dom: robot] — "One modern design over which OFAT has no advantage in number of runs is the Plackett-Burman" — [S31], last body paragraph
- **C312** [quoted] Counter: OFAT can beat fractional factorials when runs are few, the goal is improvement rather than a model, noise is small relative to effects, and the effects are additive and independent of each other. [dom: robot] — "some researchers have shown that OFAT can be more effective than fractional factorials under certain conditions (number of runs is limited, primary goal is to attain improvements in the system, and experimental error is not large compared to factor effects, which must be additive and independent of each other)." — [S31], 3rd paragraph
- **C315** [quoted] Saltelli et al. (bibliometric review): most uncertainty and sensitivity analyses still move one factor at a time along single-dimension corridors, leaving most of the input space unexplored. [dom: sim] — "most UA and SA still explore the input space; moving along mono-dimensional corridors which leave the space of variation of the input factors mostly unscathed." — [S33], abstract
- **C317** [quoted] Saltelli et al. rank misuse of sensitivity analysis in modelling as at least as serious as p-value misuse in statistics. [dom: sim] — "The misuse of sensitivity analysis in mathematical modelling is at least as serious as the misuse of the p-test in statistical modelling." — [S33], abstract
- **C319** [quoted] SALib's Morris sampler documents its sample as (G/D+1)*N/T rows, where G is the number of groups (or D, the number of parameters, when ungrouped) and T the number of trajectories N; read with each slash meaning or, that is (D+1) model runs per trajectory, (D+1)*N for N trajectories. [dom: sim] — "The resulting matrix has \((G/D+1)*N/T\) rows and \(D\) columns, where \(D\) is the number of parameters" — [S34], SALib.sample.morris.morris.sample, Returns
- **C320** [quoted] Sobol variance-based indices (Saltelli sampling) cost N*(D+2) runs for first and total order, N*(2D+2) with second order, with N recommended as a power of 2. [dom: sim] — "If calc_second_order is False, the resulting matrix has N * (D + 2) rows, where D is the number of parameters. If calc_second_order is True, the resulting matrix has N * (2D + 2) rows." — [S35], SALib.sample.saltelli / sobol sample, docstring
- **C322** [inference] Run budgets split the methods: a two-level screen needs about k+1 runs (C307, C306) and a DSD 2k+1 (C308), viable on a real robot; Morris needs r(k+1) with r trajectories (C319) and Sobol N(k+2) with N a power of 2 (C320), several times the screening cost, so variance-based SA fits simulators and pipelines, not hardware. [dom: all] — from [C306], [C307], [C308], [C319], [C320]
- **C323** [quoted] Conventional profilers report where time is spent, but optimizing that code may not improve end-to-end performance. [dom: pipe] — "these profilers only report where programs spent their time: optimizing that code may have no impact on performance." — [S36], abstract (Curtsinger and Berger, SOSP 2015)
- **C324** [quoted] Causal profiling runs experiments during execution: it virtually speeds up a line by pausing all other concurrently running code, which has the same relative effect as making that line faster. [dom: pipe] — "Each experiment calculates the impact of any potential optimization by virtually speeding up code: inserting pauses that slow down all other code running concurrently." — [S36], abstract
- **C325** [quoted] Coz-guided changes gave 9% on Memcached, 25% on SQLite and up to 68% on six PARSEC programs, mostly with edits under 10 lines. [dom: pipe] — "Guided by Coz, we improve the performance of Memcached by 9%, SQLite by 25%, and accelerate six PARSEC applications by as much as 68%; in most cases, these optimizations involve modifying under 10 lines of code." — [S36], abstract
- **C327** [quoted] Coz needs the user to mark the outcome: a progress point at the end of a unit of work (throughput) or a begin/end pair (latency); command-line progress points are disabled because they did not work well. [dom: pipe] — "To profile throughput, you must specify a progress point. To profile latency, you must specify a pair of progress points." — [S37], Using Coz, Profiling Modes
- **C329** [quoted] The USE method: for every resource, check utilization, saturation and errors; meant for early triage of systemic bottlenecks. [dom: pipe] — "For every resource, check utilization, saturation, and errors." — [S38], Summary
- **C330** [quoted] Saturation is defined as extra work a resource cannot service, often visible as a queue. [dom: pipe] — "saturation: the degree to which the resource has extra work which it can't service, often queued" — [S38], Summary, terminology
- **C331** [quoted] Gregg's own estimate: USE resolves about 80% of server issues with 5% of the effort, and leaves many problem types to other methods. [dom: pipe] — "I find it solves about 80% of server issues with 5% of the effort" — [S38], Intro (author's estimate, no method stated)
- **C335** [inference] USE needs no experiments, only observation of each resource's utilization, saturation and errors in existing runs, so it is a cheap first triage that can be applied to a single run; it locates saturated resources but, by analogy with C323, does not by itself show that relieving them moves the outcome. [dom: all] — from [C329], [C330], [C323]
- **C336** [quoted] TOC holds that a system has at least one and at most a few constraints, not tens or hundreds (a sparsity assumption parallel to effect sparsity in screening). [dom: all] — "a core principle within TOC is that there are not tens or hundreds of constraints. There is at least one, but at most only a few in any given system." — [S39], Constraints section (secondary source; primary is Goldratt, The Goal, 1984)
- **C337** [quoted] The five focusing steps: identify the constraint, exploit it, subordinate everything else, elevate it, and when it breaks go back to step 1 (the bottleneck moves). [dom: all] — "Identify the system's constraint(s). Decide how to exploit the system's constraint(s). Subordinate everything else to the above decision. Elevate the system's constraint(s). Warning! If in the previous steps a constraint has been broken, go back to step 1" — [S39], The five focusing steps
- **C338** [quoted] Counter: TOC's product-mix rule is shown unlikely to give optimal results (Linhares), and drum-buffer-rope is argued inferior to competing methods (Trietsch). [dom: all] — "has shown that the TOC approach to establishing an optimal product mix is unlikely to yield optimum results" — [S39], Criticism
- **C339** [inference] TOC's focus on the constraint and Coz's finding that optimizing where time is spent may have no impact point the same way — effort off the constraint can be wasted; Coz turns the identify step into a measured experiment rather than a judgement from time shares. [dom: pipe] — from [C323], [C324], [C337]
- **C340** [quoted] Hamada and Wu (1992): Plackett-Burman designs whose run size is not a power of two (the 12-run design is one) have complex aliasing patterns that conventional wisdom says give confusing results; their analysis, based on effect sparsity and effect heredity, exploits that aliasing to entertain interactions. [dom: robot] — "The PB designs whose run sizes are not a power of two have been criticized for their complex aliasing patterns, which according to conventional wisdom gives confusing results." — [S40], OSTI record abstract (Hamada and Wu 1992, J. Quality Technology)
- **C341** [quoted] Coz discards lines with fewer than 5 distinct virtual-speedup amounts, so it needs many in-process experiments per run (the same page reports mean 17%, max 65% overhead). [dom: pipe] — "will also discard any lines with fewer than 5 different virtual speedup amounts" — [S41], Section 3, profile analysis (overhead: abstract-level claim, same page)
- **C342** [quoted] Coz applies virtual speedup only to on-CPU events, so off-CPU waits (I/O, synchronization) are invisible to it; BCOZ (OSDI 2024) extends it. [dom: pipe] — "COZ applies virtual speedup profiling exclusively to on-CPU events as it lacks the capability to incorporate execution information from off-CPU events." — [S42], intro (pdftotext)
- **C343** [quoted] Counter to C322: polynomial-chaos and Gaussian-process surrogates fitted to a limited design give Sobol indices without the full N(k+2) runs of the real model. [dom: sim] — "replace the original, taxing model by a surrogate which is built from an experimental design of limited size" — [S43], introduction

### Q4 — Накопление знания из экспериментов — answered with a gap

- **C401** [quoted] Booking.com's experiment platform keeps every past experiment, successes and failures, in one searchable repository anyone can consult and audit [dom: all] — "Booking.com experiment platform acts as a searchable repository of all the previous successes and failures, dating back to the very first experiment, which everyone can consult and audit" — [S44], section "Central repository of successes and failures"
- **C402** [quoted] Booking.com shows past experiments in the same state their owners saw them, with the hypotheses recorded alongside [dom: all] — "The data of these previous experiments is shown in the exact same state as it was to their owners, along with the hypotheses that were put to the" — [S44], section "Central repository of successes and failures"
- **C403** [quoted] Booking.com says keeping that consistent history costs extra work (backwards-compatible reporting, retaining all experiment data) but reports it worthwhile via revisiting past failures and spreading successes [dom: all] — "it has proven immensely worthwhile as cross pollination between teams and products, by iterating on or revisiting past failures and by disseminating successes led to many improvements for our customers" — [S44], section "Central repository of successes and failures"
- **C404** [quoted] Booking.com still cannot answer topic-level questions across the repository, e.g. findings on one theme over the past year [dom: all] — "one of the challenges we are still facing is being able to answer questions such as “what were the findings related to improving the clarity of the cancellation policies in the past year” in the central reposito" — [S44], section "Central repository of successes and failures"
- **C405** [quoted] Booking.com found tagging experiments to make the repository queryable unsustainable: tags must be normalized and kept current, and discoverability stays poor [dom: all] — "this approach is proving not sustainable both because it involves making sure the tags are normalized and kept up to date and because it entails poor discoverability and usability of the central repository" — [S44], same section, next paragraph
- **C407** [quoted] Netflix-affiliated authors state that repositories of past experiments give firms strong priors on treatment effects of related experiments [dom: all] — "repositories of past experiments give firms strong priors on treatment effects from related experiments" — [S45], Sec. 1 Introduction
- **C408** [quoted] Across several empirical studies, the stylized fact is that treatment-effect distributions are centered near zero with wide dispersion; Netflix shows this for three experimentation programs [dom: all] — "treatment effect distributions are typically centered around zero, with significant dispersion around the mean. Figure 1 shows treatment effect densities for three distinct experimentation initiatives at Netflix" — [S45], Sec. 1 Introduction
- **C410** [quoted] Per Azevedo et al. (A/B testing with fat tails), with sufficiently heavy-tailed priors the optimal policy is lean experimentation: many low-powered tests [dom: all] — "For t t -distributed priors which are sufficiently heavy-tailed, the optimal allocation is to split N N units equally across the I I tests, a strategy called lean experimentation : firms should run many low-powered tests" — [S45], Sec. 2 (summary of [ADMO+20])
- **C411** [quoted] The authors note that real costs per test (accumulated complexity, human labor) are hard to measure, so the takeaway depends on the firm [dom: all] — "hidden costs per test that present as accumulated complexity, when more and more treatments are incorporated into the platform. Measuring costs of human labor for collaborative projects is not straightforward" — [S45], Sec. 3.4 The Role of Costs
- **C413** [snippet] A Zillow Marketing Science paper applies Bayesian meta-analysis to 190 A/B tests to learn a shared prior, comparing Gaussian, Student-t and Dirichlet-process-mixture priors [dom: all] — "Bayesian meta-analysis to 190 Zillow A/B tests, comparing Gaussian, Student-t, and Dirichlet process mixture priors" — [S46], search snippet (model-written)
- **C414** [inference] A registry is a precondition for cross-experiment learning: the priors in C407–C413 can only be estimated where past results of the same metric are kept, which is what C401 provides [dom: all] — from [C401], [C407], [C408]
- **C415** [quoted] Kanza et al. (2017) report that, despite countless ELNs, none became a key player because of many adoption barriers [dom: all] — "none of them have become a ‘key player’ in the ELN market, due to the many adoption barriers that have been identified in previous research and further explored in the user studies presented here" — [S47], Abstract
- **C416** [quoted] The main barriers named are cost, ease of use, and accessibility across devices [dom: all] — "The main issues identified are the cost of the current available ELNs, their ease of use (or lack of it) and their accessibility issues across d" — [S47], Abstract
- **C418** [quoted] Trial users of several ELNs found parts useful but all fell back to Word documents; one said the ELN did not contribute systematically to their work [dom: all] — "all defaulted back to Word documents. One participant suggested that this was the case because it did not contribute in a systematic way to their work" — [S47], section "ELN usage and barriers to adoption"
- **C419** [quoted] Respondents expected students to reject ELNs as an additional burden, citing resistance to change [dom: all] — "Several comments reflected their assumption of students and postgrads rejecting ELNs through “resistance to change in some groups”, noting that some students didn’t like their experiences of ELNs, and might consider using them as an “additional burden”" — [S47], section "Ease of use"
- **C421** [quoted] In focus groups, researchers found past work mostly by date, paging back chronologically, or by file name, i.e. not by topic [dom: all] — "the most common method of locating previous work was to go back through their lab book by date to locate work from a particular time period" — [S47], section "Scenarios"
- **C422** [quoted] HN user: the lab notebook's strict discipline was historically enforced by its legal role in patent priority (a company patent lawyer read and critiqued notebooks), and many rules lapsed when the US moved to first-to-file [dom: all] — "the company patent lawyer read and critiqued your notebooks, and maintained the discipline. Many of those rules became unnecessary when the US patent system joined the rest of the world by adopting "first to file" priority" — [S48], HN comment 38772315 (2023-12-26)
- **C423** [quoted] HN user: raw notes are for the note-taker as a thinking tool, and for the team they are source material for lightweight memos and decision records, not the outcome itself [dom: all] — "For the rest of the team, those raw notes are source material. That can be the input into lightweight documents like technical memos and decision records" — [S49], HN comment 38773407 (2023-12-26)
- **C425** [quoted] HN user: what makes following someone else's unpublished work frustrating is not knowing why experiments were designed as they were, so they record the why [dom: all] — "It's very frustrating to have to follow someone else's work, particularly unpublished work, without knowing what had gone into designing experiments" — [S50], HN comment 15709364 (2017-11-16)
- **C429** [inference] In the two cases read, topic-level recall is the weak point: Booking.com's registry cannot answer theme questions over a period (C404) and tagging to fix that proved unsustainable (C405); researchers in Kanza's focus groups locate past work in lab books and files by date or file name (C421) [dom: all] — from [C404], [C405], [C421]
- **C430** [inference] In the cases read, record-keeping held where something outside the author read or enforced it (a patent lawyer, C422) or where a platform stored results as a by-product (C401), while ELN trial users fell back to Word documents (C418) and respondents expected students to see ELNs as an extra burden (C419) — a pattern across four anecdotes, not a measured rule [dom: all] — from [C401], [C418], [C419], [C422]
- **C431** [quoted] The file drawer problem is the selective non-publication of null or non-significant results, which biases the evidence record [dom: all] — "This term refers to the selective non-publication of studies with null or non-significant results, which biases the evidentiary record" — [S51], page summary of Freese et al., PNAS 2025
- **C432** [quoted] Freese et al. (PNAS 2025) find that in social-science survey experiments the apparent robustness of findings is often inflated because null results are disproportionately left unpublished [dom: all] — "the apparent robustness of experimental findings is often inflated, not because of methodological flaws in individual studies, but because negative or null results are disproportionately excluded from the published literature" — [S51], page body
- **C433** [quoted] Among registered reports (outcome-blind acceptance), 61% of hypotheses were not supported, 66% for replications and 55% for original research [dom: all] — "overall, 61% of these were not supported by the results that those studies later published. For studies that sought to replicate previous findings, the percentage of null results was slightly higher, at 66%, whereas this figure stood at 55% for original research" — [S52], body (Allen and Mehler preprint, 2018)
- **C434** [quoted] That contrasts with an estimated 5–20% null results in the general literature [dom: all] — "proportion of null results presented in the general scientific literature, which the authors estimate to be between 5% and 20%" — [S52], body
- **C435** [quoted] Caveat: the registered-report sample may be skewed, as people may choose the format for hypotheses they expect to fail [dom: all] — "people might use this format strategically for hypotheses that they anticipate will not work out, given that registered reports more or less guarantee publication" — [S52], section "Still not representative"
- **C436** [inference] In one sample of registered reports (recording committed before the outcome), 61% of hypotheses came out null against an estimated 5–20% in the general literature, and nulls are disproportionately left unpublished in survey experiments; by analogy, a journal filled in only after outcomes are known risks under-recording nulls — the registered-report sample may be skewed [dom: all] — from [C433], [C434], [C432]
- **C437** [quoted] Classic empirical-Bayes priors from past experiments assume all experiments share one effect distribution, an assumption often violated by temporal nonstationarity and cross-experiment heterogeneity [dom: all] — "this exchangeability assumption is often violated due to temporal nonstationarity and cross-experiment heterogeneity" — [S53], Sec. 1 Introduction
- **C438** [quoted] The same paper concludes classical EB is not well suited to heterogeneous online experiments [dom: all] — "As a result, classical EB is not well-suited for heterogeneous online" — [S53], Sec. 2 setup
- **C440** [quoted] Deloitte Digital: when the team changes, newcomers rerun the same tests to the same conclusions for lack of cumulative insights [dom: all] — "new team members follow the previous line of thinking, running the same tests to come to the same conclusions, because they don't have the cumulative insights built out of a range of experiments" — [S54], body
- **C441** [quoted] Counter-case for ELN failure: Indiana University School of Medicine reached 829 ELN users by Aug 2021 after an institutional licence, but still lists sustaining adoption and defining successful adoption as open challenges [dom: all] — "As of August 2021, there are 829 users at IUSM. Ongoing challenges include determining what support to offer beyond the existing training, sustaining adoption of the ELN within research labs, and defining “successful” adoption" — [S55], Conclusion (JMLA case report)
- **C442** [quoted] A practitioner blog says most experiment-repository search fails because it depends on remembering the exact words someone used months earlier [dom: all] — "Most experiment “search” fails for a simple reason: it depends on remembering the exact words someone used months ago." — [S56], section "Why experiment repository search fails in real teams"

## Disconfirming evidence

- [C117] — query: `pilot study effect size estimate used to power main trial criticized unreliable Kraemer 2006` — nothing against; a supporting source instead, [C147].
- [C127], [C128], [C132] — query: `critique of exploratory versus confirmatory research distinction preregistration false dichotomy` — counter found: [C148] (Jacobucci 2022: the labels conflate practices with modelling; describe goals in detail instead).
- [C121] — query: `spike prototype code ends up in production risk "throwaway prototype" kept anyway` — practitioner counter: [C149] (blog opinion, not data).
- [C210], [C211] — query: `value of information analysis rarely used in practice why criticism limitations` — counter found: [C231], [C232] (VoI recommended but rarely applied, even in health economics).
- [C201], [C202] — query: `"two-way door" decisions criticism reversible decisions not actually reversible cost` — counter found: [C233] (reversibility decays as other work builds on a choice; practitioner essay only, no empirical study either way).
- [C205], [C207] — query: `set-based design drawbacks cost of maintaining multiple alternatives when point-based better` — counter found: [C234], [C235] (cost of carrying alternatives; apply only where risk is highest).
- [C225], [C226] — query: `myopic value of information stopping rule stops too early nonmyopic one-step lookahead failure` — counter found: [C236] (one-step VoI understates value and stops too early).
- [C310] — query: `Frey Wang adaptive one-factor-at-a-time experimentation more effective than fractional factorial` — counter found: [C312] (OFAT can win with few runs, an improvement goal, low noise and additive effects).
- [C304], [C306] — query: `effect sparsity heredity assumption fails screening Plackett-Burman complex aliasing misleading` — counter found: [C340] (non-power-of-two PB designs have complex aliasing, conventionally seen as confusing).
- [C323], [C324] — query: `Coz causal profiling limitations inaccurate virtual speedup overhead criticism` — no third-party accuracy critique found; limits recorded as [C341], [C342].
- [C322] — query: `Sobol sensitivity indices with few model runs expensive simulator GP surrogate polynomial chaos` — counter found: [C343] (surrogates cut the run count).
- [C401], [C403] — query: `experiment knowledge repository rarely consulted "past experiments" nobody reads learnings repository failure` — no measured study of repository read rates found; practitioner sources say repositories fail through poor recording and search ([C440], [C442]), which qualifies [C403] and agrees with [C404], [C405].
- [C407], [C408] — query: `priors from past A/B tests misleading empirical Bayes shrinkage pitfalls heterogeneity experiments not exchangeable` — counter found: [C437], [C438] (a shared prior assumes exchangeability, often violated); the near-zero-centred stylized fact of [C408] was not contradicted.
- [C415], [C418] — query: `electronic lab notebook adoption success rising usage survey 2023 2024 institution-wide rollout` — no recent usage survey found; one institutional counter-case [C441].

## Coverage

| Channel | Read | Gap |
|---|---|---|
| Users | [S48], [S49], [S50] (HN threads on lab notebooks and dev diaries), [S15], [S24] (practitioner blogs) | no user-channel source on how agent-skill or pipeline experiments are run in practice; MLflow/W&B adoption only from one HN thread (not cited in Findings) |
| Specialists | [S1]–[S4], [S27]–[S29] (NIST/SEMATECH e-Handbook), [S6], [S7], [S19] (XP spike), [S11] (Google SRE Workbook), [S16] (Bezos letter), [S20] (Shape Up), [S38] (Gregg), [S37] (Coz README), [S34], [S35] (SALib docs), [S44] (Booking.com), [S54] (Deloitte Digital) | Microsoft ExP experiment-review practice not read; Goldratt primary text not read (TOC via Wikipedia [S39]) |
| Data | [S5] (Eldridge 2016), [S8] (Herrmann et al.), [S21], [S26], [S33], [S36], [S41], [S43], [S45], [S53] (arXiv), [S47] (Kanza 2017), [S52] (registered reports), [S23] (VoI uptake) | Czitrom 1999, Jones & Nachtsheim 2011, Saltelli & Annoni 2010, Deng 2015, the Zillow 190-test meta-analysis, Howard 1966, Sobek/Ward/Liker 1999 not read in the original (snippet or secondary) |
| Adversarial | [S14] (Jacobucci), [S15] (Atwood), [S24] (two-way doors), [S23], [S26], [S31] (OFAT counter), [S39] (TOC criticism), [S42] (BCOZ), [S53] (EB heterogeneity), [S55] (ELN counter-case) | no third-party check of Coz prediction accuracy; no data on how often effect sparsity holds in robotics, ML or software |

Declared overruns of the ceiling (four searches, three full reads per sub-question): Q1 — 5 searches (continuation on smoke tests); Q2 — 6 full page reads (Shape Up, XP spike, arXiv 2606.07071 each brought new information); Q3 — 4 searches plus about 8 page reads (one continuation); Q4 — 5 searches (continuation on negative results). Each overrun was the single continue-once allowed when every search still brought new information.

Blocked sources: MIT Sloan Review page for Sobek/Ward/Liker 1999 (Cloudflare); scaledagileframework.com (Cloudflare, [C235] is a snippet); JMP community blog on DSD misuse (Cloudflare challenge); MIT DSpace record for Frey & Wang (the claim built on it was removed at audit); JRC repository for Saltelli & Annoni 2010. Tools: built-in WebSearch/WebFetch plus `curl` for quote confirmation; no connector used.

## Own measurements

None. The answer rests on literature, not on a claim testable here in minutes.

## Open questions

- Q1 — ledger cap — characterization study (engineering sense) and benchmark as a class of its own were not sourced; a run on NIST "characterization" and benchmark-methodology sources would settle it. Tukey 1980 and Box's sequential experimentation reached only through secondary citations.
- Q2 — ceiling — explore/exploit and multi-armed-bandit framing of "how long to keep probing" not read; a dedicated search (Gittins index, bandits in experimentation platforms) would settle it.
- Q3 — no new information — no source on screening or lever-search methods for LLM-agent skill and tool checks (`[dom: agent]`); only ablation [C134] and smoke/spike [C145], [C120] touch that domain. Primary papers for DSD (Jones & Nachtsheim 2011) and OFAT critique (Czitrom 1999) not read.
- Q4 — no new information — no measured data on how often an experiment registry or log is actually re-read; no data on how industry platforms record nulls; Microsoft ExP's experiment-review practice not read.
- Headline (audit) — that blind exploration is defensible as the first step of a series rests on an untested inference (C240) from a selection-problem result (C236); a source on the value of exploratory or sequential experimentation without a fixed decision (Box's sequential experimentation, explore/exploit or bandit literature) would settle it.
- Q2 (audit) — the step from Bezos's decision reversibility to experiment rigor (C237) is an analogy no source makes; a source that ties experiment rigor to the cost and reversibility of the decision it serves would settle it. The SAFe "apply set-based design only where risk is highest" claim (C235) could not be read (JS-rendered page).
- Q3 (audit) — the Frey & Wang adaptive-OFAT claim was removed: the cited DSpace page is Wang's 2007 thesis record, not the 2006 Technometrics paper, and does not hold the quote. Reading Frey & Wang 2006 would settle whether adaptive OFAT holds up when interactions are large, which the surviving OFAT counter (C312) excludes by requiring additive effects.
- Q4 (audit) — the claim about when a journal survives (C430) rests on four anecdotes; the Zillow shared-prior claim (C413) could not be read. A measured study of how often experiment records are re-read, by how they were produced, would settle the recording recommendation.
- Next run (outside this one's four sub-questions): whether a single-principal setup (one operator, no team) changes any of the registry and adoption findings, which come from teams and institutions.

## Sources

- [S1] https://www.itl.nist.gov/div898/handbook/pri/section3/pri31.htm — read in full
- [S2] https://www.itl.nist.gov/div898/handbook/pri/section1/pri12.htm — read in full
- [S3] https://www.itl.nist.gov/div898/handbook/pri/section3/pri33.htm — read in full
- [S4] https://www.itl.nist.gov/div898/handbook/pri/section1/pri13.htm — read in full
- [S5] https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0150205 — read in full
- [S6] https://www.jamesshore.com/v2/books/aoad1/spike_solutions — read in full
- [S7] https://c2.com/xp/SpikeSolution.html — passage
- [S8] https://arxiv.org/html/2405.02200v2 — passage
- [S9] https://www.psychologicalscience.org/journals/perspectives/1745691612463078/ — snippet only
- [S10] https://en.wikipedia.org/wiki/Ablation_(artificial_intelligence) — passage
- [S11] https://sre.google/workbook/canarying-releases/ — passage
- [S12] https://en.wikipedia.org/wiki/Smoke_testing_(software) — passage
- [S13] https://pmc.ncbi.nlm.nih.gov/articles/PMC4917389/ — passage
- [S14] https://pmc.ncbi.nlm.nih.gov/articles/PMC9792672/ — passage
- [S15] https://blog.codinghorror.com/the-prototype-pitfall/ — passage
- [S16] https://www.sec.gov/Archives/edgar/data/1018724/000119312516530910/d168744dex991.htm — read in full
- [S17] https://www.cambridge.org/core/journals/design-science/article/setbased-design-a-review-and-new-directions/DD708BAB57193C6635CA85C7508FE82E — read in full
- [S18] https://www.lesswrong.com/lw/i8n/how_to_measure_anything — read in full
- [S19] http://www.extremeprogramming.org/rules/spike.html — passage
- [S20] https://basecamp.com/shapeup/1.2-chapter-03 — passage
- [S21] https://arxiv.org/html/2606.07071v1 — passage
- [S22] https://arxiv.org/pdf/2212.11366.pdf — passage (opened at audit)
- [S23] https://pmc.ncbi.nlm.nih.gov/articles/PMC6125050/ — passage
- [S24] https://fffej.substack.com/p/two-way-doors-sometimes-lock-behind — passage
- [S25] https://scaledagileframework.com/set-based-design — snippet only
- [S26] https://ar5iv.labs.arxiv.org/html/0906.3149 — passage
- [S27] https://www.itl.nist.gov/div898/handbook/pri/section3/pri3346.htm — read in full
- [S28] https://www.itl.nist.gov/div898/handbook/pri/section3/pri335.htm — read in full
- [S29] https://www.itl.nist.gov/div898/handbook/pri/section3/pri3347.htm — read in full
- [S30] https://www.stat.purdue.edu/~dkjlin/documents/publications/2015/2015_StatSinica.pdf — passage (opened at audit)
- [S31] https://en.wikipedia.org/wiki/One-factor-at-a-time_method — passage
- [S32] https://dspace.mit.edu/handle/1721.1/39332 — snippet only
- [S33] https://arxiv.org/abs/1711.11359v2 — passage
- [S34] https://salib.readthedocs.io/en/latest/api/SALib.sample.morris.html — passage
- [S35] https://salib.readthedocs.io/en/latest/api/SALib.sample.html — passage
- [S36] https://arxiv.org/abs/1608.03676v1 — passage
- [S37] https://github.com/plasma-umass/coz/blob/master/README.md — read in full
- [S38] https://www.brendangregg.com/usemethod.html — read in full
- [S39] https://en.wikipedia.org/wiki/Theory_of_constraints — passage
- [S40] https://www.osti.gov/biblio/6976814 — passage (opened at audit)
- [S41] https://ar5iv.labs.arxiv.org/html/1608.03676 — passage
- [S42] https://www.usenix.org/system/files/osdi24-ahn.pdf — passage
- [S43] https://ar5iv.labs.arxiv.org/html/1606.04273 — passage
- [S44] https://ar5iv.labs.arxiv.org/html/1710.08217 (arXiv:1710.08217) — read in full
- [S45] https://arxiv.org/html/2412.05508v1 — read in full
- [S46] https://pubsonline.informs.org/doi/pdf/10.1287/mksc.2025.0164 — snippet only
- [S47] https://jcheminf.biomedcentral.com/articles/10.1186/s13321-017-0221-3 — read in full
- [S48] https://news.ycombinator.com/item?id=38772315 — passage
- [S49] https://news.ycombinator.com/item?id=38773407 — passage
- [S50] https://news.ycombinator.com/item?id=15709364 — passage
- [S51] https://sociology.stanford.edu/file-drawer-problem-persistent-publication-bias-survey-experiments — passage
- [S52] https://www.nature.com/nature-index/news/first-analysis-of-pre-registered-studies-shows-sharp-rise-in-null-findings — passage
- [S53] https://arxiv.org/html/2511.21282v1 — passage
- [S54] https://www.deloittedigital.com/au/en/insights/perspective/why-learning-journals-should-be-part-of-your-experimentation-program.html — passage
- [S55] https://jmla.pitt.edu/ojs/jmla/article/download/1407/2085?inline=1 — passage
- [S56] https://atticusli.com/blog/posts/experiment-repository-search-that-works-how-to-build-filters-people-actually-use-audience-device-funnel-stage-risk-impact/ — passage (opened at audit)

## Audit

| Claim | Verdict | Note |
|---|---|---|
| C102 | SUPPORTED |  |
| C103 | SUPPORTED |  |
| C104 | PARTIAL | S1 does not say 'one common set of conditions' or 'varies background conditions'; those dropped |
| C105 | SUPPORTED |  |
| C106 | PARTIAL | S3 lists improved/optimal settings, troubleshooting, robustness; claim now lists those |
| C108 | SUPPORTED |  |
| C109 | SUPPORTED |  |
| C111 | SUPPORTED |  |
| C112 | SUPPORTED |  |
| C113 | SUPPORTED |  |
| C114 | SUPPORTED |  |
| C115 | SUPPORTED |  |
| C117 | SUPPORTED |  |
| C118 | SUPPORTED |  |
| C120 | SUPPORTED |  |
| C121 | SUPPORTED |  |
| C124 | PARTIAL | 'minutes long' and 'timeboxed' not in source; dropped |
| C126 | SUPPORTED |  |
| C127 | PARTIAL | source says 'often', not 'usually'; reworded |
| C128 | SUPPORTED |  |
| C129 | SUPPORTED |  |
| C130 | SUPPORTED |  |
| C132 | SUPPORTED |  |
| C133 | UNCHECKABLE | S9 behind Cloudflare challenge; could not open |
| C134 | SUPPORTED |  |
| C135 | SUPPORTED |  |
| C137 | SUPPORTED |  |
| C138 | SUPPORTED |  |
| C140 | SUPPORTED |  |
| C142 | SUPPORTED |  |
| C143 | PARTIAL | 'set in advance' not in source; dropped |
| C145 | SUPPORTED |  |
| C146 | SUPPORTED |  |
| C147 | SUPPORTED |  |
| C148 | SUPPORTED |  |
| C149 | SUPPORTED |  |
| C150 | SUPPORTED |  |
| C151 | PARTIAL | canary wording narrowed to the source's; spike and exploratory separated |
| C201 | SUPPORTED |  |
| C202 | SUPPORTED |  |
| C203 | SUPPORTED |  |
| C205 | SUPPORTED |  |
| C206 | SUPPORTED |  |
| C207 | SUPPORTED |  |
| C209 | SUPPORTED |  |
| C210 | SUPPORTED |  |
| C211 | SUPPORTED |  |
| C212 | SUPPORTED |  |
| C213 | SUPPORTED |  |
| C214 | SUPPORTED |  |
| C215 | SUPPORTED |  |
| C216 | SUPPORTED |  |
| C218 | SUPPORTED |  |
| C219 | SUPPORTED |  |
| C220 | SUPPORTED |  |
| C221 | SUPPORTED |  |
| C222 | SUPPORTED |  |
| C223 | SUPPORTED |  |
| C224 | SUPPORTED |  |
| C225 | SUPPORTED |  |
| C226 | SUPPORTED |  |
| C229 | PARTIAL | attributed to Fletcher & Stevenson's approach; 'no decision, no value' dropped as not in source |
| C230 | PARTIAL | relabelled quoted from S22 v5 PDF intro; now Larsen et al. with the 'organizations with expertise in software development and statistics' condition |
| C231 | PARTIAL | 'where VoI is most formalised' not in source; dropped |
| C232 | SUPPORTED |  |
| C233 | SUPPORTED |  |
| C234 | SUPPORTED |  |
| C235 | UNCHECKABLE | S25 page is JS-rendered; text not readable |
| C236 | PARTIAL | condition added: selection problem, real-valued items, repeated measurements |
| C237 | PARTIAL | inference reframed as an analogy from decisions to experiments; sources speak of decisions only |
| C238 | PARTIAL | 'lower bound' does not follow from the named claims; removed |
| C239 | PARTIAL | timebox bounds cost only, does not estimate value; narrowed |
| C240 | PARTIAL | softened: no read source tests one-step VoI undervaluing exploratory series |
| C241 | SUPPORTED |  |
| C302 | SUPPORTED |  |
| C303 | SUPPORTED |  |
| C304 | SUPPORTED |  |
| C305 | SUPPORTED |  |
| C306 | SUPPORTED |  |
| C307 | SUPPORTED | page renders subscripts spaced: '11 2 III 11-7 16 15 2 III 15-11 16 31 2 III 31-26 32' |
| C308 | PARTIAL | relabelled quoted from S30 (Phoa & Lin 2015): 2m+1 runs, main effects orthogonal; 2FI partial-aliasing part dropped |
| C310 | SUPPORTED |  |
| C311 | SUPPORTED |  |
| C312 | PARTIAL | condition 'effects additive and independent' added from source |
| C313 | UNSUPPORTED | S32 is the DSpace record of Wang's 2007 thesis, not Frey & Wang 2006 Technometrics; snippet text not on the page; removed |
| C314 | UNSUPPORTED | inference rested on removed C313; removed |
| C315 | SUPPORTED |  |
| C317 | SUPPORTED |  |
| C319 | PARTIAL | SALib gives (G/D+1)*N/T; claim restated in that notation, slashes read as 'or' |
| C320 | SUPPORTED | whitespace differs only |
| C322 | SUPPORTED |  |
| C323 | SUPPORTED |  |
| C324 | SUPPORTED |  |
| C325 | SUPPORTED |  |
| C327 | SUPPORTED |  |
| C329 | SUPPORTED |  |
| C330 | SUPPORTED |  |
| C331 | SUPPORTED |  |
| C335 | PARTIAL | 'cheapest' and 'real-robot' not supported; narrowed, marked as analogy with C323 |
| C336 | SUPPORTED |  |
| C337 | SUPPORTED | whitespace differs only |
| C338 | SUPPORTED |  |
| C339 | PARTIAL | source supports 'may be wasted', not 'does not raise'; reworded |
| C340 | PARTIAL | relabelled quoted from S40 OSTI abstract (complex aliasing of non-power-of-two PB); '45 interactions' and 'biased' dropped |
| C341 | SUPPORTED |  |
| C342 | SUPPORTED | pdftotext interleaves two columns; words present in order within column |
| C343 | SUPPORTED |  |
| C401 | SUPPORTED |  |
| C402 | SUPPORTED |  |
| C403 | SUPPORTED |  |
| C404 | SUPPORTED |  |
| C405 | SUPPORTED |  |
| C407 | SUPPORTED |  |
| C408 | SUPPORTED |  |
| C410 | SUPPORTED |  |
| C411 | SUPPORTED |  |
| C413 | UNCHECKABLE | S46 behind Cloudflare challenge; could not open |
| C414 | SUPPORTED |  |
| C415 | SUPPORTED |  |
| C416 | SUPPORTED |  |
| C418 | SUPPORTED |  |
| C419 | SUPPORTED |  |
| C421 | SUPPORTED |  |
| C422 | SUPPORTED |  |
| C423 | SUPPORTED |  |
| C425 | SUPPORTED |  |
| C429 | PARTIAL | narrowed to the two cases the sources describe |
| C430 | PARTIAL | narrowed to a pattern over four anecdotes, not a measured rule |
| C431 | SUPPORTED |  |
| C432 | PARTIAL | added 'social-science survey experiments' and 'often' from source |
| C433 | SUPPORTED |  |
| C434 | SUPPORTED |  |
| C435 | SUPPORTED |  |
| C436 | PARTIAL | narrowed to one sample, by analogy |
| C437 | SUPPORTED |  |
| C438 | SUPPORTED |  |
| C440 | SUPPORTED |  |
| C441 | SUPPORTED |  |
| C442 | PARTIAL | relabelled quoted with the 'Most experiment “search” fails' passage; duplicate-experiments part dropped |

Label verdict: open — the headline (blind exploration defensible as the first step of a series, C240) and the rigor-by-reversibility step (C237) rest on inferences no read source tests, and the Q2 SAFe claim (C235) was unreadable; resolved the unfavourable way, the Summary's answer on "собирать вслепую" and on rigor scaling would change.
Quote check: experiment-taxonomy-economics-2026-12-06.md: 120 quoted claim(s): 100 found, 1 NOT FOUND, 19 unfetchable, 0 no source

## Disposition

| Recommendation | State | Where |
|---|---|---|
| У эксперимента первым полем идёт решение, которое он может изменить, и класс по карте; строгость берётся из класса, а не одна на всех | deferred | unfiled: решается на /grill механизма экспериментов |
| «Стоит ли» — может ли исход сдвинуть решение дороже цены; когда не посчитать — таймбокс с остановкой по умолчанию | deferred | unfiled: решается на /grill механизма экспериментов |
| Поиск рычагов — screening на железе, Morris/Sobol в симуляции, USE→Coz в программах; OFAT — только при немногих прогонах, малом шуме и аддитивных эффектах | deferred | unfiled: решается на /grill механизма экспериментов |
| Запись создаётся до исхода, нули сохраняются, запись — побочный продукт прогона; известное слабое место — поиск по теме | deferred | unfiled: решается на /grill механизма экспериментов |
