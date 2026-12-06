---
topic: experiment-data-capture
tags: area:experiments, research
source_provenance: /research invocation (run 1 of 2) from a side session preparing the /grill of a unified experiment mechanism; run 2 is experiment-taxonomy-economics-2026-12-06
status: open
audit: 2026-12-06 — 167 claims: 147 SUPPORTED, 20 PARTIAL, 0 UNSUPPORTED, 0 UNCHECKABLE
---

## Question

На экспериментах нужно собирать максимум сырых данных, для гипотез просто выбирать только, что нужно им. Потому что если собирать данные только для того, что хотим измерить, новые данные будут только в следующей итерации, а если замерять всё, даже на данный момент ненужное, при пост-анализе в "ненужных" данных может найтись что-то интересное. И пост-фактум через долгое время можно будет сравнить что-то, что на данный момент, например, не очевидно. Можно сделать скилл "experiment", например. И это полезно в любой работе, например в redrobot эксперименты с реальным роботом, или с алгоритмом в симуляции, или мелкая проба между двумя кандидатами, или просто надо проверить гипотезу. В music-intel-mcp, попробовать собрать данные реплеем, или попробовать конвеер, или для решения нужны данные по разнице подходов. В jarvis, нужно проверить работает ли скилл или прикрученный инструмент как надо, или сработает ли метод подключения куда-то. И все эти эксперименты нужны чисто для того, чтобы понять, стоил ли вкладываться в какой-то вариант, чинить, улучшать, заменить, рассматривать новый вариант, найти bottleneck или просто собрать данные в слепую, потому что для продвижения вперёд непонятно даже куда копать(а после эксперимента будет на чём основывать поиски и дальнейшие эксперименты). Поиск рычагов тоже. [...] Я бы сначала запустил исследование(я) по тому, что вообще нужно от экспериментов, какие они бывают, для чего, маленькие эксперименты, большие, дешёвые, дорогие. Список не законченный, дополни от себя по тому, что я подразумеваю. Вот полностью направление это исследовать, чтобы на грилл уже работать с данными, а не мнениями и идеями с потолка.

Asked: всё направление экспериментов; answering: сбор и хранение данных эксперимента — сырьё целиком против только нужного гипотезе, цена этого, ценность и риски пост-анализа, сопоставимость прогонов через долгое время — because таксономия, экономика и накопление знаний идут отдельным run 2 (`experiment-taxonomy-economics-2026-12-06`), а аппаратная методика (матрица случаев, порог выборки, root cause) и LLM-evals уже есть в `docs/research/`.

Sub-questions:
- **Q1.** Записывать всё против целевого замера, на практике: как это делают робототехника (rosbag/MCAP `record -a`), ML-трекинг (autolog, системные метрики), observability (wide events, high-cardinality), лабораторная наука (хранение сырых данных). Что рекомендуют и какую цену называют: хранение, накладные расходы, искажение измеряемого, «болото данных», секреты и приватность в сырье.
- **Q2.** Ценность незапланированных данных: задокументированные случаи, когда данные, собранные не под гипотезу, позже дали находку (вторичный анализ, архивы, телеметрия), и случаи, когда не дали (dark data, логи, которые никто не читает). Есть ли количественные оценки.
- **Q3.** Валидность пост-анализа таких данных: garden of forking paths, HARKing, множественные сравнения. Как практики разделяют exploratory и confirmatory: hypothesis-generating, holdout, подтверждение следующим прогоном, preregistration.
- **Q4.** Что записать, чтобы прогон был сравним через месяцы: окружение, версии, конфиг, сиды, состояние железа и калибровки, внешние условия; дрейф; provenance (W3C PROV, FAIR, ELN, ML-трекеры); как такая запись ломается на практике.

Каждая находка помечена доменом в конце claim: `robot` — дорогие прогоны на реальном роботе; `sim` — симуляция/RL; `pipe` — конвейеры данных и реплей; `agent` — проверки скиллов и инструментов LLM-агента. Пометка домена — суждение сборщика о переносимости, а не утверждение источника: почти ни один источник не изучает эти четыре домена напрямую (см. Coverage).

## Summary

**Короткий ответ на тезис «записывать максимум сырья».** Источники поддерживают его наполовину. Ни одна из прочитанных практик не рекомендует неограниченную запись всего в масштабе [C141]; общая форма у робототехники, observability и GLP — *широкая, но структурированная* запись на единицу интереса (самодостаточный файл состояния робота, одно широкое событие на запрос, сырьё, достаточное для реконструкции отчёта), а не узкая заранее выбранная метрика и не свалка; физика частиц, напротив, отбирает триггером [C142]. Ценность незапланированных данных задокументирована, но измерена только для курируемых, находимых архивов; для «просто сохранённого» сырья есть лишь опросные оценки [C233], [C232]. Пост-анализ такого сырья по определению exploratory, и находка из него — гипотеза для следующего прогона, а не вывод [C309], [C310], [C341]. Сопоставимость через месяцы ломается не на «забыли записать метрику», а на окружении, зависимостях, недетерминизме и дрейфе внешних сервисов — их надо записывать архивными копиями с хэшами содержимого (lock-файл сам по себе — ещё указатель) и идентификаторами бэкенда [C437], [C430]; на реальном роботе источники сравнивают лаборатории относительно перепрогнанного эталона, а перенос этого на сравнение через месяцы на одном роботе не проверен [C442].

**Q1 — запись всего против целевого замера.** Робототехника даёт инструмент «записать всё» (`ros2 bag record -a`) [C101] и совет делать записи самодостаточными [C102], но тот же Foxglove считает «хранить всё» посильным только на 1–2 прототипах и советует заранее решать, что хранить [C106], с хранением по классам данных: лёгкая телеметрия бессрочно, тяжёлые сенсоры — пока к ним обращаются [C107]. Observability пришла к одному широкому событию на запрос как к средству и полезности, и контроля цены [C117], [C125], но с сэмплированием [C126], а агрегированные метрики остаются самым дешёвым способом для инфраструктуры даже по словам Honeycomb [C128]. Лабораторная наука (US GLP) определяет сырьё как то, что нужно для реконструкции отчёта, и хранит его ограниченный срок [C130], [C131]; физика частиц отбрасывает почти всё триггером (LHCb пишет ~2 кГц из 40 МГц) [C134]. Названные цены: множитель хранения ×5 и счета, растущие быстрее трафика [C122], [C124]; рекордер, который не успевает, теряет данные или падает по памяти [C108], [C109]; искажение измеряемого измерено только в робототехнике (ros2_tracing: 0.0033 мс на сообщение) [C110], у ML-трекеров есть лишь правила большого пальца без процентов [C115], [C143]; «болото данных» — обзор 2026 года считает обещание «храним сырьё, схему потом» в основном несбывшимся, с организационными, а не техническими причинами [C139], [C140]. Секреты и приватность: OWASP перечисляет, что нельзя писать в логи как есть [C135]; OpenTelemetry для GenAI по умолчанию *не* пишет промпты и ответы, только opt-in [C137], [C138]; W&B по умолчанию записывает git-состояние [C116] — для проверок агента полный захват промптов и вывода инструментов требует заранее решённой редакции и доступа [C144]. Аргумент за сырьё есть и сильный: производные (разметка, датасеты, чекпойнты) можно пересобрать, записанный момент — нет, и сырьё отвечает на вопросы, которых ещё не задавали [C145], [C146] (источник — продавец хранилища); но даже он требует политики захвата и базовой выборки нормальной работы, потому что запись только аномалий не имеет базы для сравнения [C147]. И «записать все топики» ≠ «записать всё»: bag не видит внутренних вычислений и узких мест [C111].

**Q2 — ценность незапланированных данных.** Подтверждённые случаи: архивные публикации по данным Hubble выходят сейчас в темпе более чем в 3 раза выше, чем у исходных команд [C201], и среди них самые цитируемые работы [C203]; данные JADE (1979–1986) переанализировали методами, которых при съёмке не было, и получили точные измерения [C206], [C207] — но благодаря большим индивидуальным усилиям и везению [C208], [C209]. Для генных архивов (GEO) хотя бы одно стороннее переиспользование найдено у ≥20% наборов (нижняя граница) [C211], а сторонняя ценность приходит позже собственной: свои повторные работы авторы публикуют в основном в первые два года после первой публикации по набору [C212]. Отрицательная сторона: треть data-papers MSR не переиспользована [C213]; в 10-летнем исследовании сенсорных сетей чужие данные почти никогда не были предметом новой работы [C222], [C223]; даже программы, движимые гипотезой, оставляют 30–50% телескопного времени без публикации, и самый частый ответ PI — «ещё работаю с данными», так что разрыв между собранным и проанализированным не особенность сбора без гипотезы [C219], [C220], [C221]. Популярные цифры «dark data» (55%, 0.5%, 90%, 61%) — опросы вендоров, оценка без метода или неотслеженная ссылка; единственная измеренная цифра вендора (Coralogix: редкие шаблоны логов почти не запрашивают) — о концентрации запросов, не о доле; измеренной доли проанализированных хранимых данных не найдено [C231], [C232]. Инженерный случай: целевые логи не смогли классифицировать сбой, потому что сами были повреждены, и расследованию пришлось идти в сырые core dumps [C234]. Вывод (inference): измеренная ценность идёт от архива с документацией и находимостью, а не от факта хранения [C233].

**Q3 — валидность пост-анализа.** Проблема множественных сравнений возникает даже без «рыбалки», потому что каждое решение обработки зависит от увиденных данных [C301]; такие результаты — более слабое свидетельство, а не ложь [C302]; данные, которые уже смотрели, строго exploratory [C310], [C314], а механизм HARKing — hindsight bias [C334]. Exploration при этом прямо поддерживается [C335], [C308]. Маршруты разделения: второй, чисто подтверждающий прогон с заранее записанным планом [C305], [C306] — особенно где новые данные дёшевы [C304]; запечатанная часть выборки (split/holdout) [C311], [C336]; маскирование/слепой анализ [C319], [C325], [C326]; объявление того, что аналитик уже знает о данных [C316] — с признанием, что это не работает полностью [C317]; multiverse-анализ [C312]. Контрдоводы: holdout, к которому многократно обращаются адаптивно, тоже переобучается [C339]; пререгистрация в сравнении 193 на 193 не дала устойчивых свидетельств защиты от p-hacking/HARKing [C340]; ослепление стоит дорого и мешает искать систематики [C330], [C331]. Четыре лаборатории с практиками строгости (подтверждающие тесты, большие выборки, пререгистрация, прозрачность) получили 86% репликаций против ~50% в прошлых попытках (16 находок, сравнение с прошлым, не контролируемое) [C342]; конфликт с [C340] не разрешён. Выбор маршрута следует за ценой перепрогона: дёшев — подтверждать новым прогоном; недоступен — запечатывать часть данных (если их хватает на разбиение), маскировать или анализировать все сравнения [C341].

**Q4 — сопоставимость через месяцы.** Что требуют: идентификаторы кода с библиотеками и middleware и описание железа (IEEE RAS R-Articles) [C405], наборы данных тестов и статистическая уверенность [C406]; параметры, версии кода, метрики (MLflow) [C411]; хэши содержимого зависимостей и параметров (DVC) [C412]; окружение и полная конфигурация роботизированной системы [C439]; для LLM — `system_fingerprint`, имя снапшота, параметры сэмплинга и повторные прогоны [C429], [C430]. Состояние железа, калибровку и внешние условия ни один прочитанный трекер не обещает — это пользовательские поля [C413]. Как ломается: сид не гарантирует воспроизведения между релизами и платформами [C414]; при фиксированных сидах разброс до 2.9% точности и до 52.4% по классам [C416], и 83.8% опрошенных об этом не знали [C417]; в RL один только сид даёт статистически разные распределения [C420]; один и тот же LLM-сервис за три месяца сменил 84% на 51% на одной задаче [C425] (оспорено как сдвиг ответа по умолчанию [C427]), а «детерминированно» настроенные LLM разнятся до 15% между прогонами [C428]; Jupyter-ноутбуки: 24% исполнились, 4% воспроизвели результат [C431], установка заявленных зависимостей падает в 61–68% [C432]; R-скрипты из репликационных пакетов падают в 74% [C435]; каждая пятая научная статья страдает от гниения ссылок [C436]. Отсюда: запись должна хранить архивные копии с хэшами содержимого, а не только указатели; lock-файл сам по себе — ещё указатель [C437]. Для реального робота: между двумя лабораториями — 20% разницы [C438], точная воспроизводимость установки считается недостижимой [C441], поэтому лаборатории сравнивают относительно локально перепрогнанного эталона [C440], [C442]; что дрейф во времени на одном роботе ведёт себя как разница между лабораториями — допущение, этими источниками не проверенное [C442]. Детерминизм достижим на фиксированном железе и софте ценой скорости [C423], [C424], [C419].

**Что добавляет к ведущим отчётам.** `hardware-experiment-methodology-2026-07-28.md` отвечает, *как планировать* прогон на железе (матрица случаев с заранее записанным ожиданием, порог выборки, опровергающие случаи до объявления root cause); `llm-eval-methodology-2026-07-27.md` — *как гейтить* по LLM-eval (pass^k, двусторонний набор, неблокирующий первый потребитель). Этот отчёт их темы не переисследует и добавляет четыре оси, которых там нет: объём и цену захвата (Q1), свидетельства ценности незапланированных данных (Q2), отделение exploratory от confirmatory, когда данные собраны раньше гипотезы (Q3), и состав записи прогона для сравнения через месяцы (Q4). Точка стыка: повторные прогоны pass^k из LLM-отчёта согласуются с [C428], [C430] — без повторов запись проверки агента не фиксирует поведение.

**Рекомендации для грилла механизма экспериментов** (все — входы для решения, не решения):

1. Захват по умолчанию — широкий, но структурированный: самодостаточная запись прогона на единицу интереса, хранение по классам данных и сроку, а не неограниченная свалка и не одна целевая метрика [C141], [C142], [C107], [C147].
2. Запись прогона хранит окружение (версии, конфиг, сиды) архивными копиями с хэшами содержимого, а не только ссылками и lock-файлами; для проверок агента — снапшот модели, идентификатор бэкенда и повторы; для реального робота — перепрогон фиксированного эталона рядом с новым условием, по аналогии с межлабораторным сравнением (для сравнения через месяцы не проверено) [C437], [C430], [C442].
3. Находка из пост-анализа сырья помечается exploratory и подтверждается: свежим прогоном там, где он дёшев (sim, pipe, agent); там, где дорог (robot), — запечатанной частью выборки, если данных хватает на разбиение, маскированием или анализом всех сравнений [C341]; эффективность пререгистрации спорна [C340], [C342].
4. Редакция секретов и доступ к сырью решаются до записи, особенно для промптов и вывода инструментов агента [C135], [C137], [C144].
5. Ценность сохранённого сырья зависит от того, найдут ли его: индекс прогонов с описанием важнее объёма хранения [C233], [C212].

### Сводка по доменам

| Домен | Что из находок ложится прямо | Опора |
|---|---|---|
| robot | запись дорогая и ограничена диском/каналом; хранить по классам данных; между лабораториями сравнивают относительно перепрогнанного эталона, перенос на месяцы не проверен | [C105], [C106], [C107], [C438], [C442] |
| sim | перепрогон дёшев → находку проверять свежим прогоном; сид не фиксирует результат | [C304], [C341], [C416], [C420] |
| pipe | одно широкое событие на единицу с фиксированной схемой; записывать содержимое, а не ссылки | [C117], [C121], [C412], [C437] |
| agent | промпты/вывод — opt-in и с редакцией; модель за именем дрейфует; нужны повторы | [C137], [C144], [C425], [C428], [C430] |

## Findings

### Q1 — Записывать всё против целевого замера — answered with a gap

- **C101** [quoted] `ros2 bag record -a` records every available topic and picks up new topics that appear during recording {dom: robot, sim} — "The command above will record all available topics and discovers new topics as they appear while recording." — [S1], Recording section
- **C102** [quoted] Foxglove recommends self-contained recording files that hold everything needed to reproduce the robot state later, without rebuilding old code {dom: robot, pipe} — "Files should contain all the information needed to faithfully reproduce the robot’s state at that point in time in the future." — [S2], Recording > Use self-contained files (A. Macneil, 2024-01-15)
- **C103** [quoted] Foxglove recommends splitting recordings by time, about one minute per file, sized back from an ideal file size, and splitting light telemetry from heavy sensor data into separate files {dom: robot, pipe} — "Split data files by recording time – 1 minute per file is a common standard." — [S2], Recording > Split files by time or topic
- **C104** [quoted] Foxglove names compression as a trade of robot disk space for CPU and memory overhead on the robot itself {dom: robot} — "it can save disk space on your robot, but also increase overhead like CPU and memory usage" — [S2], Recording > Use compression to conserve space
- **C105** [quoted] Foxglove gives the bandwidth gap: robots may record over 1 GB/s while a site may have 10 to 100 Mbps upload {dom: robot} — "Robots may record over 1GB of data per second, but a site may have only 10 to 100 Mbps of upload bandwidth." — [S2], Uploading
- **C106** [quoted] Foxglove says keeping everything is feasible only at 1-2 prototypes and advises deciding early what to keep versus discard to control storage cost at production scale {dom: robot, sim} — "It may be feasible to hold onto everything your robots record when working with 1 or 2 prototypes" — [S2], Uploading > Be selective about what to import and save
- **C107** [quoted] Foxglove recommends per-data-class retention: lightweight telemetry may be kept indefinitely, heavy data dropped once it stops being accessed (e.g. past a month) {dom: robot, pipe} — "Storing lightweight telemetry data indefinitely may be fine, but make opinionated calls on more heavyweight data." — [S2], Uploading > Be selective about what to import and save
- **C108** [quoted] The MCAP benchmark names the failure mode of a recorder that cannot keep up: an unbounded queue ending in OOM, or dropped messages and data loss {dom: robot, sim} — "If a bag recorder can't keep up with the stream of messages, either the incoming message queue grows unbounded, resulting in an OOM, or some messages are dropped, resulting in data loss." — [S3], introduction
- **C109** [quoted] A 2019 rosbag2 report (SQLite plugin, one simulated 30 fps camera stream) saved only 32 of about 138 images in 4.6 s; old and since superseded by MCAP, it is one case of a recorder losing data at a high data rate (one topic, not record-all) {dom: robot} — "4,6 seconds recording: only 32 of ~138 images got saved" — [S4], issue body, 2019-05-22
- **C110** [quoted] ros2_tracing (LTTng) measured an average end-to-end message-latency overhead of 0.0033 ms with all ROS 2 instrumentation enabled, which its authors judge fit for production real-time systems {dom: robot} — "the end-to-end message latency overhead, when enabling all ROS 2 instrumentation, is on average 0.0033 ms" — [S5], abstract (Bédard, Lütkebohle, Dagenais; RA-L 2022)
- **C111** [quoted] The same paper says topic recording alone (bags) does not capture internal computation or performance bottlenecks, so record-all topics is not record-everything {dom: robot, sim} — "Standard, middleware-based data recording does not provide sufficient information on internal computation and performance bottlenecks." — [S5], abstract
- **C112** [quoted] MLflow system metrics (CPU, GPU, memory, network, disk) are sampled every 10 s by default and the interval and samples-per-log are configurable; the docs give no overhead figure {dom: sim, agent} — "By default, system metrics are sampled every 10 seconds and are directly logged after sampling." — [S6], Customizing logging frequency
- **C113** [quoted] W&B's system-metrics reference page says metrics are logged every 15 seconds {dom: sim, agent} — "`wandb` automatically logs system metrics every 15 seconds." — [S7], top of page
- **C114** [quoted] A W&B support article gives a different default, 10 seconds; the vendor's own docs disagree with C113 {dom: sim, agent} — "By default, system metrics are collected every 10 seconds." — [S8], article body
- **C115** [quoted] W&B claims minimal training impact only under normal use, defined as logging under once per second and a few MB per step, and warns excessive logging causes disk I/O issues; no measured overhead percentage is given {dom: sim, agent} — "Normal use includes logging at a rate of less than once per second and limiting data to a few megabytes per step." — [S9], article body
- **C116** [quoted] In the W&B SDK Settings signature `disable_git` and `disable_code` both default to False, so git-state capture is on unless disabled; `save_code` defaults to None, so whether code itself is saved by default is not settled by this page {dom: sim, agent} — "disable_git: bool = False," — [S10], Settings signature; described as "Whether to disable capturing the git state."
- **C117** [quoted] Stripe's canonical log line: besides normal logs, each request emits one long line at its end with the request's key characteristics, which makes queries faster to write and run {dom: pipe, agent} — "requests also emit one long log line at the end that includes many of their key characteristics" — [S11], introduction (Brandur Leach)
- **C118** [quoted] Stripe names the storage cost of verbose logs: long-term retention outside cold storage is expensive given low reuse odds, and the compact canonical lines are what they archive {dom: pipe} — "This means long-term retention in anything but cold storage is expensive" — [S11], section on retention and the warehouse
- **C119** [quoted] Stripe hardens the emitter so a failure building the canonical line never fails the request (instrumentation must not perturb the measured system) {dom: pipe, agent, robot} — "any problem constructing a canonical line will never fail a request" — [S11], implementation section
- **C120** [quoted] Stripe emits canonical data asynchronously into a stream (Kafka), batched to S3 and loaded into Presto/Redshift, to keep user operations fast {dom: pipe} — "Servers should emit canonical log data into a stream structure, and asynchronously to keep user operations fast." — [S11], Sketching a canonical logging pipeline
- **C121** [quoted] Stripe fixed the canonical line's field names as a schema contract (protocol buffer) so analytics and products built on it do not break {dom: pipe, agent} — "We already formalized the schema of our canonical log lines with a protocol buffer to use in analytics" — [S11], warehouse / product section
- **C122** [quoted] Majors: observability 1.0 stores the same request telemetry several ways (logs, metrics, traces, APM, RUM), a 5x or larger cost multiplier {dom: pipe} — "You’re now paying to store telemetry five different ways, in five different places, for every single request." — [S12], Observability 1.0 and the cost multiplier effect (orig. Honeycomb blog 2024-01-24)
- **C123** [quoted] Majors' worked number: 10 log lines per request per service across six services is 60 log events per request {dom: pipe, agent} — "that’s 60 log events for every request" — [S12], Unstructured logs
- **C124** [quoted] Majors: observability bills may grow 3x to 10x or more faster than traffic {dom: pipe} — "your observability bill may be growing at a rate 3x faster than your traffic is growing, or 5x, or 10x, or even more" — [S12], Ballooning costs are baked into observability 1.0
- **C125** [quoted] Majors recommends one wide, dense event per request (canonical log) for usefulness and for cost control {dom: pipe, agent} — "which collects all the vital characteristics of a request into one wide, dense event" — [S12], Structured logs
- **C126** [quoted] Majors concedes wide events have their own amplification factor (more spans per request means more events to pay for), handled by dynamic head-based or tail-based sampling {dom: pipe, agent} — "Observability 2.0 has its own amplification factor to consider." — [S12], The cost model of observability 2.0
- **C127** [quoted] Majors: the claim for wide events is not that they are cheap but that value rises with the bill {dom: pipe} — "although it is often less expensive" — [S12], closing of cost model section
- **C128** [quoted] Counter from Honeycomb itself: pre-aggregated time series remain the most cost-effective way to capture infrastructure metrics at scale {dom: pipe, robot, sim} — "pre-aggregated time-series data is still the most cost effective way to capture infrastructure metrics at scale" — [S13], section on infrastructure monitoring
- **C129** [quoted] Counter from practitioners (HN, 2024-02-27 thread on wide events): numeric metrics compress and aggregate cheaply, events do not {dom: pipe} — "Metrics (just the numbers, nothing else) can be compressed and aggregated extremely efficiently, hence cheaply" — [S14], comment 39532144
- **C130** [quoted] US GLP defines raw data as the original observations needed to reconstruct and evaluate the study report, including recorded data from automated instruments {dom: robot, sim, pipe} — "necessary for the reconstruction and evaluation of the report of that study" — [S15], 21 CFR 58.3(k)
- **C131** [quoted] GLP retention of raw data is bounded: whichever is shortest of 2 years after approval, 5 years after submission, or 2 years after the study ends when nothing is submitted {dom: robot, pipe} — "a period of at least 2 years following the date on which the study is completed, terminated, or discontinued" — [S16], 21 CFR 58.195(b)(3)
- **C132** [quoted] GLP bounds retention of fragile specimens by usefulness: kept only while their quality still allows evaluation {dom: robot} — "shall be retained only as long as the quality of the preparation affords evaluation" — [S16], 21 CFR 58.195(c)
- **C133** [quoted] GLP accepts true copies (photocopy, microfilm, other accurate reproductions) in place of originals {dom: pipe} — "Records required by this part may be retained either as original records or as true copies" — [S16], 21 CFR 58.195(g)
- **C134** [quoted] Big-physics counterexample to record-everything: LHCb sees 40 MHz bunch crossings but records about 2 kHz, the limit set by offline computing, chosen by a trigger for the physics of interest {dom: robot, sim, pipe} — "The event rate that can be recorded is limited by the offline computing capacity to about 2kHz." — [S17], Trigger system
- **C135** [quoted] OWASP lists data that should usually not be logged directly but removed, masked, hashed or encrypted: source code, session ids, access tokens, passwords, connection strings, encryption keys, sensitive PII {dom: robot, sim, pipe, agent} — "should usually not be recorded directly in the logs, but instead should be removed, masked, sanitized, hashed, or encrypted" — [S18], Data to exclude
- **C136** [quoted] OWASP names the threat: logs holding technical secrets become a stepping stone for deeper attacks {dom: pipe, agent} — "Logs contain technical secrets such as passwords." — [S18], confidentiality threats
- **C137** [quoted] OpenTelemetry GenAI conventions: model instructions, user messages and outputs are sensitive and often large; instrumentations SHOULD NOT capture them by default but offer opt-in {dom: agent} — "OpenTelemetry instrumentations SHOULD NOT capture them by default, but SHOULD" — [S19], Capturing instructions, inputs, and outputs
- **C138** [quoted] The OTel spec gives the reasons: storage cost, regulation, and the need for different access models for operational versus user data {dom: agent, pipe} — "Recording large or sensitive content in telemetry may be problematic due to high" — [S19], same section, continues "storage costs, regulatory requirements, or the need to enforce different access models"
- **C139** [quoted] A 2026 review (64 sources plus ~500 field reports) finds the store-raw, postpone-schema promise of data lakes mostly unmet {dom: pipe, robot, sim} — "Fifteen years on, that promise has mostly gone unmet" — [S20], abstract (preprint, not peer reviewed)
- **C140** [quoted] The same review places the root causes of swamps in organisation (deferred governance decisions) more than technology {dom: pipe} — "The root causes are organizational far more than technical." — [S20], abstract
- **C141** [inference] No practice read here recommends unbounded record-everything at scale; each bounds it: Foxglove by data class and access-based retention, Stripe and Majors by one wide event per request plus sampling, GLP by keeping what reconstructs the report for a fixed term, LHCb by a trigger {dom: robot, sim, pipe, agent} — from [C106], [C107], [C117], [C125], [C126], [C130], [C131], [C134]
- **C142** [inference] In robotics (Foxglove), observability (Stripe, Majors) and GLP the recommended shape is broad-but-structured capture at the unit of interest (self-contained file, one event per request, raw data that reconstructs the report), not a pre-chosen narrow metric and not an undifferentiated dump; particle physics (LHCb, [C134]) is the exception, selecting by trigger {dom: robot, sim, pipe, agent} — from [C102], [C117], [C125], [C130], [C139]
- **C143** [inference] Among the sources read here, perturbation of the measured system is quantified only in robotics (recorder drops or OOM, tracing 0.0033 ms); ML tracking docs give rules of thumb with no overhead percentage, and observability sources handle it by design (async emit, never fail the request) {dom: robot, sim, pipe, agent} — from [C108], [C110], [C112], [C115], [C119], [C120]
- **C144** [inference] For agent-skill checks, full prompt and tool-output capture is the case OTel makes opt-in, and default git-state capture in tracking SDKs can carry secrets that OWASP says to strip; raw capture there needs redaction and access control decided up front {dom: agent} — from [C116], [C135], [C137], [C138]
- **C145** [quoted] A storage vendor argues raw recordings outlive labels because labels freeze the taxonomy and input format of their time while raw data can answer questions not yet asked (vendor with a stake in retention) {dom: robot, sim} — "Labels encode today’s taxonomy and today’s model input format. Raw video can answer questions you haven’t asked yet." — [S21], section on keeping derived data and dropping raw
- **C146** [quoted] The same source names the asymmetry: derived artefacts can be rebuilt with labour or compute, the recorded moment cannot {dom: robot, sim, pipe} — "Labels, curated datasets, and checkpoints can all be rebuilt with labeling hours or GPU time. The recorded moment can’t be recreated." — [S21], "Why the raw recording is the deletion you can’t undo"
- **C147** [quoted] Even this pro-retention source rejects both extremes: anomaly-only capture lacks a baseline of normal operation, and capture with no policy grows several times larger for little added value {dom: robot, sim, pipe} — "An archive with no capture policy grows several times larger with little added training value." — [S21], privacy and cost section; baseline point: "A fleet that uploads only outtakes has no record of normal operation around them."

### Q2 — Ценность незапланированных данных — answered with a gap

- **C201** [quoted] In the MAST/STScI bibliography study, the rate of HST archival publications overtook papers by the original observing teams within a decade of launch and is now more than 3 times higher (a rate comparison, not a share of all papers). {dom: robot, pipe} — "For HST the rate of archival publications exceeded those authored by the original observing teams within a decade of launch, and is now more than 3 times higher." — [S22], Abstract
- **C202** [quoted] Output from one HST observing program can continue for decades. {dom: robot, pipe} — "The production of articles resulting from any given observing program can extend for decades." — [S22], Abstract
- **C203** [quoted] Archival-research articles include some of the most-cited astronomy papers ever: two MAST archival articles exceed 10,000 citations. {dom: robot, pipe} — "Two MAST archival research articles have more than 10,000 citations" — [S22], Section on citations (Figure 6 discussion)
- **C204** [quoted] MAST staff classify data usage by hand and found the archival/GO classification was sometimes ambiguous and some historical classifications inaccurate, so archival counts carry classification error. {dom: pipe} — "some small fraction of the human classifications in our database were not accurate" — [S22], Section on classification re-review
- **C205** [quoted] Earlier HST metrics estimated archival papers at 34% of HST papers (654 of 1870) for 2000-2003, the only years for which that estimate then existed. {dom: robot, pipe} — "654 are archival HST papers. This amounts to 34 % of the HST papers." — [S23], section 3.4 (PDF text)
- **C206** [quoted] Particle physics: JADE e+e- data (taken 1979-1986) were resurrected and re-analysed with theory and methods that did not exist when the data were taken. {dom: robot, sim, pipe} — "The advances in theoretical knowledge and analysis methods with respect to those available in the 1980s, in particular for the modelling of hadronic final states, have lead to an improved measurement" — [S24], DPHEP report section 2.1.1
- **C207** [quoted] The JADE re-analysis turned a low-precision but energy-unique measurement into several precise measurements of the running strong coupling. {dom: robot, sim, pipe} — "A measurement with rather poor precision but otherwise unique in its energy range25 could be converted to several precise measurements proving the running of the strong coupling constant26." — [S24], DPHEP report section 2.1.1
- **C208** [quoted] The same DPHEP report says the JADE success depended on heavy individual effort and luck, so it is not evidence that preserved data pay off by default. {dom: robot, pipe} — "this success entailed huge individual commitment and some elements of good luck" — [S24], DPHEP report section 2.1.1
- **C209** [quoted] DPHEP: earlier preservation attempts for LEP, SLD and JADE data had mixed results because of technical and practical difficulties. {dom: robot, pipe} — "past attempts of data preservation by the LEP experiments5, of SLD data6 at SLAC and of JADE data7 from the PETRA collider at DESY have had mixed results" — [S24], Section 1.1
- **C210** [quoted] Gene-expression archives (GEO/ArrayExpress): for 100 datasets deposited, an estimated 40 third-party reuse papers by year 2, 100 by year 4, over 150 by year 5 (detected via accession numbers in PubMed Central full text). {dom: pipe} — "for 100 datasets deposited in year 0, we estimated that 40 papers in PubMed reused a dataset by year 2, 100 by year 4, and more than 150 data reuse papers had been published by year 5" — [S25], Abstract (Piwowar and Vision 2013, PeerJ 1:e175)
- **C211** [quoted] In the same study a very conservative estimate found 20% of GEO datasets deposited 2003-2007 reused at least once by third parties (a lower bound; most deposits show no detected reuse by this method). {dom: pipe} — "a very conservative estimate found that 20% of the datasets deposited between 2003 and 2007 had been reused at least once by third parties" — [S25], Abstract
- **C212** [quoted] Authors publish most of their own reuse papers within two years of their first publication on the dataset, while third-party reuse papers keep accumulating for at least six years, so the value of a dataset to others arrives later than its value to the collector. {dom: robot, pipe} — "Authors published most papers using their own datasets within two years of their first publication on the dataset, whereas data reuse papers published by third-party investigators continued to accumulate for at least six years." — [S25], Abstract
- **C213** [quoted] Software-engineering data papers (MSR data showcase): 65% were used in other studies, with a long-tail distribution, so about a third were not. {dom: pipe, agent} — "We found that 65% of the data papers have been used in other studies, with a long-tail distribution in the number of strong citations." — [S26], Abstract (Kotti et al., Empirical Software Engineering)
- **C214** [quoted] Microarray studies with data in a public repository got 9% more citations (95% CI 5-13%) than similar studies without, in a multivariate regression on 10,555 studies (observational, not causal). {dom: robot, sim, pipe} — "studies that made data available in a public repository received 9% (95% confidence interval: 5% to 13%) more citations than similar studies for which the data was not made available" — [S25], Abstract
- **C215** [quoted] The 9% estimate is far below the 69% found by an earlier study of the same data type; adding covariates shrank the effect. {dom: pipe} — "Our estimate of citation benefit, 9% as per the multivariate regression, is notably smaller than the 69% (95% confidence intervals of 18% to 143%) citation advantage found by Piwowar, Day & Fridsma (2007)" — [S25], Discussion
- **C216** [quoted] Across 531,889 PLOS and BMC articles, a data availability statement linking to a repository is associated with up to 25.36% higher citation impact (model-based association). {dom: robot, sim, pipe} — "We also find an association between articles that include statements that link to data in a repository and up to 25.36% ($\pm$~1.07%) higher citation impact on average, using a citation prediction model." — [S27], Abstract (Colavizza et al. 2020, PLOS ONE)
- **C217** [quoted] Even under mandates, only 20.8% of PLOS and 12.2% of BMC papers in 2017-2018 linked data in a repository. {dom: pipe} — "In 2017 and 2018, 20.8% of PLOS publications and 12.2% of BMC publications provided DAS containing a link to data in a repository." — [S27], Abstract
- **C218** [quoted] Natural experiment (journal policy changes, 17 vs 13 journals): no statistically significant citation difference just before vs after data-posting policies; the effect appears only with enforcement (IV estimate 97 extra citations, SE 34, two journals). {dom: pipe} — "empirical articles published just before their change in editorial policy have citation rates with no statistically significant difference from those published shortly after the shift" — [S28], Abstract (Christensen et al. 2019, PLOS ONE)
- **C219** [quoted] ESO: earlier studies found 30-50% of programmes allocated telescope time produce no refereed publication; a follow-up surveyed 1278 non-publishing programmes from 2006-2013. {dom: robot, pipe} — "The recent studies by Sterzik et al. (2015, 2016) have shown that 30-50 % of the programmes allocated time at ESO do not produce a refereed publication." — [S29], Abstract (Patat et al. 2018, The Messenger 170)
- **C220** [quoted] The most common single reason ESO PIs gave for not publishing was that they were still working on the data (14%); the most common two-option answer paired lack of PI resources with still working on the data (5%). {dom: robot, pipe} — "The most popular single-option response was ”8. I am still working on the data” (14 %)" — [S30], Section II (questionnaire results)
- **C221** [inference] Hypothesis-driven programmes also leave much allocated data unpublished (ESO 30-50%, most common single reason: still working on the data), so a gap between collected and analysed data is not specific to data collected without a hypothesis; separately, at HST archival use outpaces the original teams' output. {dom: robot, pipe} — from [C201], [C219], [C220]
- **C222** [quoted] Embedded sensor-network research (CENS, 10-year study): researchers were willing to share but rarely asked, and external data were mostly used as background or baselines, not as the focus of new research. {dom: robot, pipe} — "We found that CENS researchers are willing to share their data, but few are asked to do so" — [S31], Abstract (Wallis et al. 2013, PLOS ONE)
- **C223** [quoted] In the CENS study, data from external sources rarely were the foreground of research. {dom: robot, pipe} — "Data from external sources rarely are the focal point, or foreground of research." — [S31], Results
- **C224** [quoted] Splunk dark-data figure: 55% of an organisation's data is dark. Method: a vendor-sponsored opinion survey of ~1,300 business and IT managers in 7 countries (TRUE Global Intelligence, Oct 2018-Jan 2019); respondents estimated the share, nothing was measured. {dom: pipe, agent} — "Fifty-five percent of an organization's data is "dark" -- unquantified and untapped -- according to new global research by TRUE Global Intelligence, sponsored by Splunk." — [S32], p.2-3 and About the survey p.5
- **C225** [quoted] Splunk survey distribution: a third of respondents say over 75% of their data is dark; 11% say under a quarter (self-reported). {dom: pipe, agent} — "A full third of respondents report that more than 75 percent of their organization's data is dark." — [S32], p.3
- **C226** [quoted] IDC/EMC Digital Universe 2012: about 3% of the digital universe was tagged and 0.5% analysed, called a generous estimate; the report gives no method for this number and its denominator includes transient data never stored. {dom: pipe} — "the amount of information in the digital universe that is "tagged" accounts for only about 3% of the digital universe in 2012, and that which is analyzed is half a percent of the digital universe" — [S33], p.3
- **C227** [quoted] The IDC denominator counts transient data (unrecorded calls, unsaved TV images, purged surveillance frames), so 0.5% analysed is not a share of stored data. {dom: pipe} — "Much of the digital universe is transient -- phone calls that are not recorded, digital TV images that are watched (or "consumed") that are not saved" — [S33], Executive summary
- **C228** [quoted] The widely repeated IBM figure (90% of sensor and A/D-converted data never used) appears on Wikipedia attributed to IBM; its primary source was not found in this run. {dom: robot, pipe} — "IBM estimate that roughly 90 percent of data generated by sensors and analog-to-digital conversions never get used." — [S34], Lead section, ref [4]
- **C229** [quoted] Observability telemetry: Omdia (relayed in an Elastic-sponsored whitepaper listing) reports 61% of organisations never analyse at least 30% of their stored telemetry; vendor-channel survey, method not shown. {dom: pipe, agent} — "According to Omdia, 61% of organizations never analyze at least 30% of their stored telemetry" — [S35], Whitepaper summary (Elastic, 2026-11-16)
- **C230** [quoted] Dynatrace vendor survey: half of organisations don't collect or discard 86% of their logs on average, to cut cost, i.e. much log data is dropped before anyone could read it. {dom: pipe, agent} — "50% of organizations don’t collect or discard 86% of their logs on average" — [S36], FAQ section
- **C231** [quoted] A vendor analysis of 50 customers' logs (Coralogix, 2016) found log templates arriving under 10 times a day are almost never queried (1 query every 20 days across all 50 customers). {dom: pipe, agent} — "Templates that arrive less than 10 times a day are almost never queried" — [S37], point 5
- **C232** [inference] No measured (non-survey) estimate of the share of stored enterprise or log data ever analysed was found: the dark-data numbers (55%, 0.5%, 90%, 61%) are vendor surveys, an unexplained analyst estimate over a transient-inclusive denominator, or untraced; the one measured vendor data point found (Coralogix) concerns query concentration on log templates, not the share of data analysed. {dom: pipe, agent} — from [C224], [C226], [C227], [C228], [C229], [C231]
- **C233** [inference] The measured reuse numbers found here come from curated, discoverable archives (MAST, GEO, MSR data papers): 20-65% of deposited datasets show detected reuse and archival output can outgrow PI output; for uncurated stores (enterprise logs, sensor streams) the sources found give survey estimates and one vendor query-concentration figure, so the measured evidence of value found concerns archived, documented data, while for merely retained raw data there are individual cases ([C206], [C234]) but no measure. {dom: robot, sim, pipe, agent} — from [C201], [C211], [C213], [C232]
- **C234** [quoted] OpenAI engineering case (18-year-old libunwind bug): application logs could not classify the crash because the logged stack traces were themselves corrupt, so the investigation fell back to inspecting raw core dumps by hand, which was too labour-intensive to give a trustworthy count {dom: pipe, agent} — "stack-corruption bugs are hard to classify from logs alone because the logged stack traces are themselves corrupted or missing" — [S38], early investigation section; also "We manually inspected more cores and found some additional examples, but that process was too labor-intensive to give us a trustworthy data set."

### Q3 — Валидность пост-анализа — answered with a gap

- **C301** [quoted] The multiple-comparisons problem arises even when only one analysis is run and nobody fishes, because each data-processing choice is contingent on the data at hand; the problem is defined over the data that could have occurred. {dom: robot, sim, pipe, agent} — "Researcher degrees of freedom can lead to a multiple comparisons problem, even in settings" — [S39], 14 Nov 2013 version; Abstract
- **C302** [quoted] Gelman and Loken treat significant results from data-contingent analyses as exploratory rather than false: the evidence is weaker than stated, not necessarily wrong. {dom: robot, sim, pipe, agent} — "exploratory, and when we look at exploratory results we must be aware of their uncertainty and" — [S39], sec 4.1 Summary
- **C303** [quoted] The authors say full preregistration hardly seems possible for most of their own applied work because the key hypotheses only emerged from looking at the data. {dom: robot, pipe, agent} — "time. For most of our own research projects this strategy hardly seems possible: in our many" — [S39], sec 4.3 The way forward
- **C304** [quoted] They tie the value of preregistration to how cheap it is to get more data: it may make sense where fresh data is easy to collect. {dom: sim, agent} — "where it is typically not so difficult to get more data, preregistration might make sense. In two" — [S39], sec 4.3
- **C305** [quoted] Recommended pattern: two experiments, the first exploratory but theory-based, the second purely confirmatory with its own preregistered protocol (pre-publication replication, likened to external validation in statistics and CS). {dom: robot, sim, agent} — "being purely confirmatory with its own preregistered protocol. All three of the papers we have" — [S39], sec 4.3
- **C306** [quoted] Worked example cited: Nosek, Spies and Motyl found a large significant effect, re-ran with a predetermined protocol at an estimated >99% power, and the replication failed (p = .59). {dom: robot, sim, agent} — "the replication had over 99% power. Nonetheless, the attempted replication was unsuccessful, with" — [S39], sec 4.3
- **C307** [quoted] Where new data cannot be gathered (observational fields), the fallback is to analyze all relevant comparisons rather than only the significant one, e.g. with multilevel modeling, which the authors admit has practical difficulties. {dom: robot, pipe} — "data. A starting point would be to analyze all relevant comparions, not just focusing on whatever" — [S39], sec 4.3
- **C308** [quoted] They warn against letting statistical purity strait-jacket science: the most valuable analyses often come from iterating with the data (Tukey, Box). {dom: robot, sim, pipe, agent} — "At the same time, we do not want demands of statistical purity to strait-jacket our science. The" — [S39], sec 4.3
- **C309** [quoted] Standard definition: steps in place before data collection count as confirmatory; unplanned analyses based on inspecting the data count as exploratory. {dom: robot, sim, pipe, agent} — "Hypothesis and data-analysis steps that were in place before data collection can be seen as confirmatory, and any additional analyses that were unplanned and based on the inspection of the data can be seen as exploratory." — [S40], Distinguishing between exploratory and confirmatory research
- **C310** [quoted] Data already explored before should strictly be treated as exploratory; this is the core problem for data captured broadly and looked at before a hypothesis exists. {dom: robot, pipe, agent} — "Therefore, analyses of datasets that have been explored before should be, strictly speaking, categorized as exploratory." — [S40], Distinguishing between exploratory and confirmatory research
- **C311** [quoted] Split-sample remedy for preexisting data: tune and validate the analysis on one part, confirm on the rest; the exploratory part can itself be declared in the preregistration. {dom: robot, pipe, agent} — "fine-tune and validate the data-analysis steps first on part of the data (i.e., exploratory) and then use the remaining data for confirmatory analyses" — [S40], Q-list, analysis section
- **C312** [quoted] For preexisting data they also suggest multiverse analysis (run plausible alternative analyses; conflicting outcomes signal fragile results). {dom: robot, sim, pipe, agent} — "If conflicting outcomes arise, the researcher should be concerned about the robustness of the results." — [S40], Q-list, analysis section
- **C313** [quoted] To make a preexisting-data preregistration credible, the analysis pipeline can be shown to exist before analysis, e.g. by submitting it run on simulated data. {dom: pipe, agent} — "researchers could also provide simulated data and data-analysis syntax to demonstrate that the data-analysis pipeline was already in place before the actual analyses were conducted" — [S40], Ensuring preregistration before data analyses
- **C314** [quoted] Even one previously analyzed variable gives prior knowledge of the data patterns, which weakens any later confirmatory claim on the same data. {dom: robot, pipe, agent} — "even if a single relevant variable has been analyzed before, the authors have prior knowledge of (parts) of the data-patterns already" — [S40], analyses of preexisting data
- **C315** [quoted] Preregistering analyses of existing data is argued to matter as much as for new data, because the analyst's prior knowledge of the data can bias hypotheses and analyses. {dom: robot, pipe, agent} — "given that researchers' hypotheses and analyses may be biased by their prior knowledge of the data" — [S41], DOI 10.15626/MP.2020.2625; Abstract
- **C316** [quoted] The template asks each author to declare, separately, what they already know about the dataset (template Q18). {dom: robot, pipe, agent} — "Provide prior knowledge for every author separately." — [S41], Question 18
- **C317** [quoted] The authors concede the prior-knowledge declaration cannot fully work: some prior knowledge is unconscious, and declarations can be false. {dom: robot, pipe, agent} — "Do note that it is unlikely that you are able to account for all the effects of prior knowledge on" — [S41], Question 18 comment
- **C318** [quoted] Any test not listed in the preregistered model section must be labeled exploratory in the final write-up. {dom: robot, sim, pipe, agent} — "remember that any test not included here must be labeled as an exploratory test in the final paper" — [S41], Question 19
- **C319** [quoted] Data masking as a blinding device for existing data: add random noise to the outcome or have someone relabel treatment levels, so analysis choices are fixed before real effects are visible (citing Dutilh, Sarafoglou and Wagenmakers 2019). {dom: robot, pipe, agent} — "For example, it is possible to add random noise to all" — [S41], data-masking comment, p. 9
- **C320** [quoted] Szollosi et al. argue that requiring or rewarding preregistration is not worthwhile if its benefits can be had by other means. {dom: robot, sim, pipe, agent} — "Requiring or rewarding the act of preregistration is not worthwhile when its presumed benefits can be achieved without it just as well." — [S42], quoting the preprint
- **C321** [quoted] Their core point: the strength of the theory, not the act of preregistering, decides the value of an inference, and preregistration does not discriminate strong from weak theory. {dom: robot, sim, pipe, agent} — "What matters is the strength of the theory upon which scientific inference rests." — [S42], quoting the preprint
- **C322** [quoted] They warn that treating preregistration as a quality badge can harm, since bad theories, methods and analyses can be preregistered too. {dom: robot, sim, pipe, agent} — "Taking preregistration as a measure of scientific excellence can be harmful, because bad theories, methods, and analyses can also be preregistered." — [S42], quoting the preprint
- **C323** [quoted] Wagenmakers' rebuttal: the goal of preregistration is narrower, protecting against unwittingly biasing results toward one's pet hypothesis, and the critique does not address it. {dom: robot, sim, pipe, agent} — "But preregistration does inoculate researchers against unwittingly biasing their results in the direction of their pet hypotheses." — [S42], rebuttal text
- **C324** [quoted] Both sides agree preregistration is not the only guard against double use of data: blinded analysis, multiverse analysis and multi-analyst projects are named alternatives. {dom: robot, sim, pipe, agent} — "there are certainly good alternatives to preregistration, such as multiverse analyses, multi-analysts projects, and blinded analyses" — [S42], Ninth Agreement
- **C325** [quoted] Particle physics defines blind analysis as measuring without seeing the answer and calls it the optimal guard against experimenter bias. {dom: robot, sim, pipe, agent} — "A Blind Analysis is a measurement performed without looking at the answer, and is the optimal way to avoid experimenter’s bias." — [S43], ar5iv HTML; sec Blind Analysis
- **C326** [quoted] Hidden signal box: events in the signal region stay hidden until method, cuts and background estimates are fixed; it fits searches where the signal region is known in advance. {dom: robot, pipe, agent} — "Any events in the signal region, often in two variables, are kept hidden until the analysis method, selection cuts, and background estimates are fixed." — [S43], ar5iv HTML; sec A. Hidden Signal Box
- **C327** [quoted] The hidden box is made larger than the signal region so the final cuts can also be chosen without bias. {dom: robot, pipe} — "Generally, the box is initially chosen to be somewhat larger than the signal region, so that the final signal cuts may be chosen without bias as well." — [S43], ar5iv HTML; sec A. Hidden Signal Box
- **C328** [quoted] For precision measurements the answer itself is hidden, e.g. KTeV added an unknown offset inside its fit program. {dom: robot, sim, pipe} — "KTeV inserted an unknown offset into its fitting program" — [S43], ar5iv HTML; sec B. Hidden Answer
- **C329** [quoted] In BaBar the blind result goes through review and changes are made before unblinding, so the review gate sits before the answer is seen. {dom: robot, pipe, agent} — "Results are presented and reviewed, before they are unblinded, and changes are made while the analysis is still blind." — [S43], ar5iv HTML; BaBar section
- **C330** [quoted] Counter: Golub argues blinding has real costs, hampering the search for systematic errors and preventing study of unexpected events in blinded regions. {dom: robot, pipe} — "However blind analysis has real costs in that it can severely inhibit the search for systematic errors and can preclude studies of unexpected events that occur in" — [S44], main text
- **C331** [quoted] Counter example: KTeV had to unhide the sign of its offset early because over-blinding blocked a proper systematic-error evaluation. {dom: robot, sim, pipe} — "So it appears that overzealous blinding (of the sign) was incompatible with a proper consideration of systematic errors." — [S44], KTeV discussion
- **C332** [quoted] Golub also says evidence that experimenter bias actually distorted physics results is thin, which weakens the case for blinding there. {dom: robot, sim} — "since, as the authors admit there is surprisingly little evidence for experimenter bias in physics research" — [S44], conclusion
- **C333** [quoted] Significance testing is built for testing predictions; applied to hypotheses generated from the same data (postdiction) it cannot be trusted. {dom: robot, sim, pipe, agent} — "In other words, NHST cannot be used with confidence for postdiction." — [S45], Standard Tools of Statistical Inference Assume Prediction
- **C334** [quoted] Hindsight bias is the mechanism behind HARKing: a data-generated explanation feels as if it had been predicted. {dom: robot, sim, pipe, agent} — "With hindsight bias, the observer uses the data to generate an explanation, a postdiction, and simultaneously perceives that they would have anticipated that explanation in advance, a prediction." — [S45], Mental Constraints
- **C335** [quoted] Exploration is endorsed, not penalized: postdiction is called vital for discovery. {dom: robot, sim, pipe, agent} — "Generating postdictions is vital for discovery of possibilities not yet considered." — [S45], intro
- **C336** [quoted] Single-dataset route: split the data, explore on one part, keep the other sealed, preregister what exploration found, then unseal; this converts postdictions into predictions for the holdout. {dom: robot, pipe, agent} — "One part is used for exploratory analysis to develop the models and predictions; the other part is sealed until exploration is complete" — [S45], Challenges, cross-validation
- **C337** [quoted] For preexisting data, whether a real test is possible depends on the analysis plan being blind to the data. {dom: robot, pipe, agent} — "The extent to which testing predictions is possible on preexisting data depends on whether decisions about the analysis plan are blind to the data." — [S45], preexisting data
- **C338** [quoted] Reported deviations from a plan still raise bias risk but keep most of the plan's value, compared with no plan. {dom: robot, sim, pipe, agent} — "There is certainly increased risk of bias with deviations from analysis plans after observing the data, even when changes are reported transparently." — [S45], Deviations
- **C339** [quoted] Counter to holdout as a clean fix: a holdout reused adaptively many times overfits too; Dwork et al. give an algorithm, built on a differential-privacy based approach, that validates many adaptively chosen hypotheses while provably avoiding overfitting. {dom: sim, agent, pipe} — "Reusing a holdout set adaptively multiple times can easily lead to overfitting to the holdout set itself." — [S46], Abstract
- **C340** [quoted] Counter to preregistration as the remedy: comparing 193 preregistered with 193 non-preregistered psychology studies found gains in power and impact but no robust evidence it prevents p-hacking or HARKing. {dom: robot, sim, pipe, agent} — "but we did not find robust evidence that preregistration prevents p -hacking and HARKing" — [S47], Abstract
- **C341** [inference] Route choice follows rerun cost: where fresh runs are cheap, treat broad-capture findings as hypotheses and confirm on a new run with a fixed plan; where new data cannot be gathered, seal part of the existing data (if there is enough to split), mask the outcome before choosing the analysis, or analyse all relevant comparisons; a holdout reused adaptively overfits. {dom: robot, sim, pipe, agent} — from [C304], [C305], [C307], [C311], [C319], [C336], [C339]
- **C342** [quoted] Protzko et al. 2023: four labs ran pilots, then confirmatory preregistered large-sample tests of 16 new findings; replications succeeded in 86% of attempts against ~50% in past replication efforts (16 findings, four labs using rigour-enhancing practices: confirmatory tests, large samples, preregistration, transparency; a comparison with past efforts, not a controlled one) {dom: robot, sim, pipe, agent} — "In contrast to past systematic replication efforts that reported replication rates averaging 50%, replication attempts here produced the expected effects with significance testing ( P < 0.05) in 86% of attempts" — [S48], abstract

### Q4 — Что записать для сопоставимости через месяцы — answered with a gap

- **C401** [quoted] W3C PROV-DM defines provenance as information about entities, activities and people involved in producing data, usable to assess its quality, reliability or trustworthiness. {dom: robot, sim, pipe, agent} — "Provenance is information about entities, activities, and people involved in producing a piece of data or thing, which can be used to form assessments about its quality, reliability or trustworthiness." — [S49], Abstract
- **C402** [quoted] In PROV an agent bearing responsibility for an activity may be a person, software or an inanimate object, so a robot, a simulator or an LLM endpoint can be modelled as an agent of a run. {dom: robot, sim, pipe, agent} — "An agent can be a person, a piece of software, an inanimate object" — [S50], 2.4 Agents and Responsibility
- **C403** [quoted] The FAIR principles require (meta)data to carry detailed provenance (R1.2) and persistent identifiers (F1). {dom: robot, sim, pipe, agent} — "R1.2. (meta)data are associated with detailed provenance" — [S51], FAIR Guiding Principles box (Wilkinson et al. 2016)
- **C404** [quoted] FAIR prescribes no specific technology or standard; it is a guide, not a specification, so it does not by itself say which fields a run record needs. {dom: robot, sim, pipe, agent} — "do not suggest any specific technology, standard, or implementation-solution; moreover, the Principles are not, themselves, a standard or a specification" — [S51], The Principles precede implementation
- **C405** [quoted] IEEE RAS R-Articles (Robotics and Automation Magazine) require complete code identifiers with library and middleware information plus a hardware description or identifier detailed enough for replication. {dom: robot} — "a hardware (HW) description or HW identifier (we need to know the physical details of the robots to be able to repeat robotics experiments)" — [S52], R-Article requirements list
- **C406** [quoted] R-Articles also require data sets of the tests run and explicitly computed statistical confidence measures, and treat videos as multimedia rather than data. {dom: robot} — "must be spelled out clearly, calculated and being retrieved on the datasets" — [S52], R-Article requirements list
- **C407** [quoted] The NeurIPS paper checklist asks, per experiment, for compute worker type, memory and execution time, plus an estimate of total compute and whether the full project needed more compute than reported (e.g. preliminary or failed experiments). {dom: sim, agent} — "does the paper provide sufficient information on the computer resources (type of compute workers, memory, time of execution) needed to reproduce the experiments?" — [S53], item 8 Experiments Compute Resources
- **C408** [quoted] The NeurIPS 2019 ML Reproducibility Checklist targets ML-specific items such as data splits and hyper-parameter ranges. {dom: sim, pipe} — "with items related to test/validation/train splits, hyper-parameter ranges" — [S54], 2.5 (Pineau et al., NeurIPS 2019 program report)
- **C409** [quoted] After NeurIPS 2019 introduced a voluntary code policy, the share of authors submitting code rose from under 50% to nearly 75%. {dom: sim} — "The number of authors willingly submitting code is quickly increasing, from less than 50% a year ago, to nearly 75%." — [S54], Section 3 findings
- **C410** [quoted] Only 34% of NeurIPS 2019 reviewers found the checklist answers useful for evaluating a submission. {dom: sim} — "34% responded Yes" — [S54], Section 4
- **C411** [quoted] MLflow Tracking logs parameters, code versions, metrics and output files per run. {dom: sim, pipe} — "The MLflow Tracking is an API and UI for logging parameters, code versions, metrics, and output files when running your machine learning code" — [S55], MLflow Tracking intro
- **C412** [quoted] DVC writes a dvc.lock per pipeline holding a content hash for every dependency and output and the full key and value of each parameter, which lets it detect when inputs changed. {dom: pipe, sim} — "Regular dependency entries and all forms of output entries (including metrics and plots files) are also listed (per stage) in dvc.lock , including a content hash field ( md5 , etag , or checksum )." — [S56], dvc.lock file
- **C413** [inference] The trackers read here capture code version, params, metrics and data hashes but none of the pages read promises calibration or external conditions, and hardware state only as runtime system metrics ([C112], [C113]); those must be added as custom fields. {dom: robot, sim, pipe} — from [C411], [C412], [C405], [C112], [C113]
- **C414** [quoted] PyTorch states fully reproducible results are not guaranteed across releases, commits or platforms, nor between CPU and GPU even with identical seeds. {dom: sim, pipe} — "Completely reproducible results are not guaranteed across PyTorch releases, individual commits, or different platforms. Furthermore, results may not be reproducible between CPU and GPU executions, even when using identical seeds." — [S57], Reproducibility notes, intro
- **C415** [quoted] cuDNN convolution autotuning benchmarks several algorithms and can be a source of run-to-run nondeterminism. {dom: sim} — "cuDNN library, used by CUDA convolution operations, can be a source of nondeterminism across multiple executions of an application." — [S57], CUDA convolution benchmarking
- **C416** [quoted] Pham et al. (ASE 2020): implementation-level factors alone, with algorithmic seeds fixed, gave up to 2.9% accuracy difference and up to 52.4% per-class accuracy difference across identical training runs. {dom: sim} — "implementation-level factors alone cause the accuracy difference across identical training runs to be up to 2.9%, the per-class accuracy difference to be up to 52.4%" — [S58], Section 1 Introduction
- **C417** [quoted] In Pham et al.'s survey, 83.8% of 901 researchers and practitioners were unaware of or unsure about implementation-level variance. {dom: sim} — "83.8% of the 901 participants are unaware of or unsure about any implementation-level variance" — [S58], Abstract
- **C418** [quoted] Pham et al. found implementation-level variance in all evaluated versions of TensorFlow, CNTK, Theano and cuDNN. {dom: sim} — "All core libraries (TensorFlow, CNTK, and Theano) and low-level libraries (e.g., cuDNN) exhibit implementation-level variance across all evaluated versions." — [S58], Abstract
- **C419** [quoted] Zhuang et al.: tooling-induced nondeterminism barely moves top-1 accuracy but strongly affects performance on parts of the data distribution; eliminating it cost up to 746%, 241% and 196% overhead on different GPU architectures. {dom: sim} — "While top-line metrics such as top-1 accuracy are not noticeably impacted, model performance on certain parts of the data distribution is far more sensitive to the introduction of randomness." — [S59], Abstract
- **C420** [quoted] Henderson et al. (deep RL): ten trials with the same hyperparameters, split into two groups of five, gave statistically different distributions from varying the random seed alone. {dom: sim, robot} — "We demonstrate that the variance between runs is enough to create statistically different distributions just from varying random seeds." — [S60], Random Seeds and Trials
- **C421** [quoted] Henderson et al. name both extrinsic (hyperparameters, codebases) and intrinsic (seeds, environment properties) factors as affecting RL reproducibility. {dom: sim, robot} — "Reproducibility can be affected by extrinsic factors (e.g. hyperparameters or codebases) and intrinsic factors (e.g. effects of random seeds or environment properties)." — [S60], Introduction
- **C422** [quoted] AMD Primus guide: bitwise determinism also needs the same world size, parallelism layout and library versions; changing GPU count or ROCm/Megatron versions can change numerics with everything else fixed. {dom: sim} — "Changing TP/PP/DP, GPU count, or ROCm/Megatron versions can change numerics even with everything else fixed." — [S61], Determinism levels
- **C423** [quoted] Counter to C414-C416: seeded reproducibility on the same hardware and software is described as cheap, and bitwise determinism is achievable at a speed cost via deterministic kernels and disabled autotuning. {dom: sim} — "Reproducible (seeded)**—same seed + same config + same hardware/software gives the *same trajectory*. Achieved with fixed seeds; cheap." — [S61], Determinism levels
- **C424** [quoted] PyTorch offers torch.use_deterministic_algorithms to force deterministic kernels and raise an error on known-nondeterministic ops. {dom: sim} — "torch.use_deterministic_algorithms() lets you configure PyTorch to use deterministic algorithms instead of nondeterministic ones where available, and to throw an error if an operation is known to be nondeterministic" — [S57], Avoiding nondeterministic algorithms
- **C425** [quoted] Chen, Zaharia, Zou: GPT-4 March 2023 scored 84% on prime-vs-composite questions, the June 2023 version 51%; the same named service changed substantially within months. {dom: agent} — "GPT-4 (March 2023) was reasonable at identifying prime vs. composite numbers (84% accuracy) but GPT-4 (June 2023) was poor on these same questions (51% accuracy)" — [S62], Abstract
- **C426** [quoted] Chen et al. conclude that behavior of the same LLM service can change substantially in a short time and call for continuous monitoring. {dom: agent} — "LLM service can change substantially in a relatively short amount of time" — [S62], Abstract
- **C427** [quoted] Counter to C425: Kapoor (via Scientific American) argues the prime drop may be an illusion from a shifted default answer, not lost capability. {dom: agent} — "Kapoor speculates that the shift in prime detection could be an illusion" — [S63], body
- **C428** [quoted] Atil et al.: five LLMs configured to be deterministic, 8 tasks, 10 runs: accuracy varied up to 15% across runs, best-to-worst gap up to 70%, and none gave repeatable accuracy on all tasks. {dom: agent} — "We see accuracy variations up to 15% across naturally occurring runs with a gap of best possible performance to worst possible performance up to 70%." — [S64], Abstract
- **C429** [quoted] OpenAI exposes a system_fingerprint identifying the combination of model weights, infrastructure and config; it changes when OpenAI updates serving configuration, and outputs may differ even when seed and fingerprint match. {dom: agent} — "The system fingerprint is an identifier for the current combination of model weights, infrastructure, and other configuration options used by OpenAI servers to generate the completion." — [S65], Model level controls
- **C430** [inference] For agent checks, a run record needs the provider's backend identifier (where one exists, e.g. system_fingerprint), the model snapshot name, sampling params and seed, and repeated runs, since the model name alone does not pin behavior. {dom: agent} — from [C425], [C428], [C429]
- **C431** [quoted] Pimentel et al. (MSR 2019): of 863,878 attempted executions of valid Jupyter notebooks, 24.11% ran without errors and 4.03% reproduced the same results. {dom: pipe, sim} — "only 24.11% executed without errors and only 4.03% produced the same results" — [S66], Section I
- **C432** [quoted] Only 149,259 of ~1.4M notebooks sat in repositories declaring module dependencies, and installing declared dependencies failed at 67.55% (setup.py), 61.17% (requirements.txt), 65.20% (Pipfile). {dom: pipe, sim} — "The failure rate for these files were 67.55%, 61.17%, and 65.20%, respectively" — [S66], Section IV.G
- **C433** [quoted] FileNotFoundError/IOError from absolute paths or missing data hit 12.59% of executed notebooks. {dom: pipe} — "FileNotFoundError and IOError (12.59% of the notebooks)" — [S66], Section IV.G
- **C434** [quoted] Counter to C431: a 2025 paper reports, secondhand, that Pimentel et al.'s extended study found trying different cell execution orders raised the reproducibility rate from 4.90% to 15.04%, so the 4% figure partly reflects one fixed cell order. {dom: pipe} — "using different combinations of cell orders increased the reproducibility rate from 4.90% to 15.04%" — [S67], related-work section (Hossain & Koop 2025, citing Pimentel et al. EMSE 2021)
- **C435** [quoted] Trisovic et al.: re-executing 9000+ R files from 2000+ Harvard Dataverse replication packages in a clean environment, 74% crashed initially and 56% after automatic code cleaning. {dom: pipe} — "of R files crashed in the initial execution, while 56" — [S68], Abstract
- **C436** [quoted] Klein et al.: across 3.5M+ STM articles (1997-2012), one in five suffers reference rot; among articles that cite web resources, seven in ten. {dom: robot, sim, pipe, agent} — "When only considering STM articles that contain references to web resources, this fraction increases to seven out of ten." — [S69], Abstract
- **C437** [inference] Recorded pointers (URLs, declared dependencies — whose install failed in 61-68% of cases even for requirements files — and absolute paths) decay; a run record that stays comparable needs archived copies plus content hashes (as in dvc.lock) to detect changed inputs; a lockfile alone is still a reference. {dom: robot, sim, pipe, agent} — from [C432], [C433], [C436], [C412]
- **C438** [quoted] MIRRER (NIST-funded framework, award 70NANB20H199) cites a 20% performance variation when one robot experiment was reproduced across two labs. {dom: robot} — "a 20% variation in performance was observed in [ 13 ] when reproducing an experiment across two labs" — [S70], Introduction
- **C439** [quoted] MIRRER treats the environment (e.g. ambient lighting, bin layout) and the full robot system configuration (perception, planners, hardware) as context to be specified per experiment. {dom: robot} — "Environment where the task is being performed (e.g., ambient lighting, layout of bin with objects and kits)" — [S70], Terminology
- **C440** [quoted] RB2: fixed hardware and objects make numbers reproducible but less general, while loose protocols make results non-reproducible; RB2 uses local relative rankings pooled across labs instead of absolute numbers. {dom: robot} — "If the benchmark is kept restrictive (fixed hardware, objects), the numbers are reproducible but the setup becomes less general." — [S71], Abstract
- **C441** [quoted] MIRRER quotes the position that precisely reproducible robot setups are impossible, so absolute benchmark numbers are meaningless. {dom: robot} — "building precisely reproducible robotic setups is impossible and therefore absolute performance numbers on a benchmark task are meaningless." — [S70], Introduction
- **C442** [inference] For cross-lab comparison of real-robot results, RB2 and the work MIRRER cites rank against a locally re-run baseline rather than absolute numbers, because physical setups cannot be precisely reproduced; using the same method for comparisons across months on one robot assumes drift over time behaves like cross-lab variation, which these sources do not test. {dom: robot} — from [C440], [C441], [C438]
- **C443** [quoted] Magnusson et al. (ACL Findings 2023, 10,405 NLP checklist responses): reporting of efficiency, validation performance, summary statistics and hyperparameters increased after the checklist; only 46% of submissions claim to open-source code. {dom: agent, sim} — "reporting of information on efficiency, validation performance, summary statistics, and hyperparameters after the Checklist" — [S72], Abstract
- **C444** [quoted] Counter: across 56,800 papers at five AI venues 2014-2024, code-and-data sharing rose from 11% to 64%, but the improvement predates the checklists, suggesting checklists were not the direct cause; the 28%-to-64% reproducibility figure is inferred from documentation, not tested. {dom: sim, agent} — "Improvements in documentation practices predate the introduction of reproducibility checklists" — [S73], Abstract

## Disconfirming evidence

- [C101] — query: `ros2 bag record -a dropped messages high CPU github issue rosbag2` — record-all can drop data or exhaust memory at high rates: [C108], [C109] (C109 is 2019/SQLite, superseded by MCAP).
- [C125] — query: `wide events criticism too expensive metrics still needed "wide events" counterpoint` — metrics remain the cheapest for aggregates even per Honeycomb: [C128], [C129].
- [C130] — query: `CERN LHC trigger system discards most collision events 40 MHz only fraction stored` — big physics discards most raw data by design: [C134].
- [C115] — query: `wandb slows down training overhead github issue logging performance` — user slowdown reports seen only as snippets, not entered; they fit C115's own heavy-logging caveat.
- [C141] / [C106] — query: `robotics fleet "log everything" keep all sensor data for training data engine never delete raw data value` — a storage vendor's pro-retention argument: [C145], [C146]; it still asks for a capture policy and a baseline sample, [C147]. No source found backing unbounded retention of all raw sensor data.
- [C201] — query: `percentage of observing programmes that never produced a publication telescope bibliography ESO HST unpublished data` — [C219], [C220]: hypothesis-driven programmes also leave 30–50% unpublished.
- [C210] — query: `most deposited research datasets never reused or downloaded empirical study repository` — reuse is concentrated and often absent: [C213], [C222], [C223].
- [C214] — query: `open data citation advantage confounding causal no effect natural experiment data sharing citations` — no significant effect without enforcement: [C218].
- [C224] — query: `"dark data" statistic 90% source unverified criticism methodology IBM claim` — no primary source for IBM 90%; Splunk 55% is a perception survey: [C228], [C232].
- [C233] — query: `retrospective analysis of old logs or telemetry revealed unexpected finding years later case study raw data retained` — an engineering case where the targeted record failed and raw core dumps were needed: [C234]; no study with numbers found, so C233 stands.
- [C305] — query: `exploratory findings replicate without confirmatory study replication rate of exploratory vs confirmatory results evidence` — no head-to-head study; the pilot-then-confirm pipeline result [C342] supports rather than refutes C305.
- [C336] — query: `reusable holdout adaptive data analysis overfitting to holdout set repeated reuse` — counter: [C339].
- [C338] — query: `preregistered studies undisclosed deviations hypotheses not followed preregistration fails to prevent p-hacking evidence` — counter: [C340]; a 93%-deviation figure seen only in a snippet, not entered.
- [C325] — query: `blind analysis particle physics Klein Roodman 2005` (plus Golub 2023 read) — counters: [C330], [C331], [C332].
- [C431] — query: `Jupyter notebooks reproducibility extended study cell execution order 15% Pimentel Empirical Software Engineering 2021` — [C434] (secondhand, via a 2025 paper): 15.04% with alternative cell orders.
- [C425] — query: `"Is GPT-4 getting worse over time" critique Chen Zaharia Zou prime numbers behavior vs capability` — [C427]: may be a default-answer shift; drift in behaviour itself not disputed.
- [C416] — query: `bitwise deterministic GPU training achieved same hardware fixed seed reproducible "run-to-run" determinism cost negligible` — determinism achievable at a speed cost: [C423], [C424]; overhead figures in [C419].
- [C409] — query: `reproducibility checklist did not improve reproducibility empirical evaluation conference checklist effect` — [C444]: improvement predates checklists.
- [C438] — query: `real robot experiments reproducibility study calibration hardware variability across labs same policy different results benchmark` — surfaced DUCKIENet (arXiv 2009.04362) reporting low cross-lab variance; not read, not entered — open.

## Coverage

| Channel | Read | Gap |
|---|---|---|
| Users | [S14] (HN thread), [S4] (rosbag2 issue) | thin: practitioner threads were read for two Q1 points only; Reddit not used per skill rule |
| Specialists | [S1]–[S3], [S6]–[S13], [S15]–[S19], [S21], [S38], [S49]–[S57], [S61], [S65] | no funder/journal raw-data policy (NIH, EU); no ELN source; W&B environment-capture page unreadable (JS shell) |
| Data | [S5], [S20], [S22]–[S31], [S39]–[S41], [S43], [S45]–[S48], [S58]–[S60], [S62], [S64], [S66], [S68]–[S73] | no measured share of stored enterprise/log data ever analysed; no measured overhead % for ML trackers; no empirical study of calibration drift on real robots over time |
| Adversarial | [S32]–[S37] (dark data), [S13], [S14], [S42], [S44], [S46], [S47], [S63], [S67], [S73] | robot camera/bystander privacy in bags not covered by a primary source |

Overruns, declared: every sub-question exceeded the 4-search / 3-read ceiling — Q1 10 searches + 4 disconfirming, ~15 page reads (four practices plus two cross-cutting costs); Q2 6 + 4 searches, 9 full reads; Q3 6 searches, 7 full reads; Q4 9 searches (4 disconfirming), ~25 targeted fetches, 3 full reads; plus 4 main-thread disconfirming searches. In each case reads kept adding new primary numbers. The Q1 ledger ended at 20,893 characters, over the 20,000 cap, after the main-thread disconfirming entries C145–C147 were appended.

Tools: built-in WebSearch/WebFetch plus `curl` (quotes confirmed against page text; PDFs via `pdftotext`). No connector used. Blocked: CERN Courier (DNS failure), GO FAIR (403), TiCS (paywall; Szollosi et al. quoted via Wagenmakers' sentence-by-sentence breakdown), Baker 2016 Nature survey text not extractable.

Domain tags are the gatherers' judgement of transfer; almost no source studies robot runs, RL simulation or LLM-agent checks directly — the exceptions are [S1]–[S5], [S19], [S21], [S52], [S60], [S62]–[S65], [S70], [S71].

## Own measurements

None. The questions turn on published practice and empirical studies, not on a behaviour testable here in minutes.

## Open questions

- Q1 — gap — measured runtime overhead of MLflow/W&B system metrics and autolog: would be settled by a local benchmark of a training loop with and without the tracker (a candidate local experiment for the grill, not run here).
- Q1 — gap — privacy of robot camera data in bags (faces, bystanders) and funder/journal raw-data retention rules: next run.
- Q2 — no measured source — share of stored log/telemetry/sensor data ever analysed; only vendor surveys exist. Would be settled by access-log analysis of an actual store (e.g. querying how many recorded runs in redrobot/jarvis were ever reopened).
- Q2 — not searched in depth — fleet/robot telemetry reuse cases (Tesla/Waymo-type data engines).
- Q3 — not read — Kerr 1998 (HARKing), look-elsewhere effect (Gross & Vitells), Weston et al. 2019; registered reports; the Szollosi et al. text itself.
- Q3 — conflict — does preregistration protect confirmatory results? [C340] finds no robust evidence against p-hacking/HARKing, [C342] reports 86% replication with preregistered confirmation but without a controlled comparison: would be settled by a controlled comparison of preregistered vs non-preregistered confirmation on the same findings.
- Q4 — gap — whether re-running a fixed reference baseline keeps one real robot's results comparable across months: the sources ([C440], [C442]) use it across labs only; would be settled by repeated reference runs on one robot over months or a calibration-drift study.
- Q4 — not read — DUCKIENet (arXiv 2009.04362) as a possible counter to cross-lab variance [C438]; empirical calibration drift on real robots; ELNs; W&B environment capture; LLM drift beyond OpenAI and after 2024.
- Next runs (from the full question, outside this run's narrowing): taxonomy, economics, lever-finding and knowledge accumulation — run 2, `experiment-taxonomy-economics-2026-12-06`.

## Sources

- [S1] ros2/rosbag2 README (rolling) — https://raw.githubusercontent.com/ros2/rosbag2/rolling/README.md — passage
- [S2] Foxglove, Best practices for recording and uploading robotics data (2024-01-15) — https://foxglove.dev/blog/best-practices-for-recording-and-uploading-robotics-data — read in full
- [S3] MCAP docs, rosbag2 storage plugin benchmarks — https://mcap.dev/guides/benchmarks/rosbag2-storage-plugins — passage
- [S4] ros2/rosbag2 issue #123 (2019) — https://github.com/ros2/rosbag2/issues/123 — passage
- [S5] Bédard et al., ros2_tracing (arXiv 2201.00393v4) — https://arxiv.org/abs/2201.00393v4 — abstract
- [S6] MLflow docs, System metrics — https://www.mlflow.org/docs/latest/ml/tracking/system-metrics/ — passage
- [S7] W&B docs, system metrics reference — https://docs.wandb.ai/models/ref/python/experiments/system-metrics.md — passage
- [S8] W&B support, How often are system metrics collected — https://docs.wandb.ai/support/models/articles/how-often-are-system-metrics-collected.md — passage
- [S9] W&B support, Will wandb slow down my training — https://docs.wandb.ai/support/models/articles/will-wandb-slow-down-my-training.md — passage
- [S10] W&B docs, Settings reference — https://docs.wandb.ai/models/ref/python/experiments/settings.md — passage
- [S11] Stripe, Fast and flexible observability with canonical log lines — https://stripe.com/blog/canonical-log-lines — read in full
- [S12] C. Majors, The cost crisis in observability tooling — https://charity.wtf/p/the-cost-crisis-in-observability-tooling — read in full
- [S13] Honeycomb, The meh-trics reloaded — https://www.honeycomb.io/blog/the-meh-trics-reloaded — passage
- [S14] Hacker News thread on wide events (2024-02-27) — https://news.ycombinator.com/item?id=39529775 — passage (via Algolia API)
- [S15] 21 CFR 58.3 (US GLP definitions) — https://www.law.cornell.edu/cfr/text/21/58.3 — passage
- [S16] 21 CFR 58.195 (US GLP retention) — https://www.law.cornell.edu/cfr/text/21/58.195 — passage
- [S17] LHCb outreach, trigger system — https://lhcb-outreach.web.cern.ch/?p=2102 — passage
- [S18] OWASP Logging Cheat Sheet — https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html — passage
- [S19] OpenTelemetry semantic conventions, GenAI spans — https://raw.githubusercontent.com/open-telemetry/semantic-conventions-genai/main/docs/gen-ai/gen-ai-spans.md — passage
- [S20] Data-lake/data-swamp review (arXiv 2606.08266v1, preprint) — https://arxiv.org/abs/2606.08266v1 — abstract
- [S21] Backblaze, The physical AI data flywheel only works if you keep the data (storage vendor) — https://www.backblaze.com/blog/the-physical-ai-data-flywheel-only-works-if-you-keep-the-data/ — passage
- [S22] MAST/STScI HST bibliography study (arXiv 2512.18101v1) — https://arxiv.org/html/2512.18101v1 — read in full
- [S23] HST publication metrics (astro-ph/0406655) — https://arxiv.org/pdf/astro-ph/0406655 — passage
- [S24] DPHEP, Status report of the DPHEP study group (arXiv 1205.4667v1) — https://arxiv.org/pdf/1205.4667v1 — read in full
- [S25] Piwowar & Vision 2013, Data reuse and the open data citation advantage (PeerJ) — https://www.ncbi.nlm.nih.gov/pmc/articles/PMC3792178/ — read in full
- [S26] MSR data showcase papers reuse study (arXiv 2111.14583) — https://ar5iv.labs.arxiv.org/html/2111.14583 — read in full
- [S27] Colavizza et al., The citation advantage of linking publications to research data (arXiv 1907.02565v3) — https://arxiv.org/abs/1907.02565v3 — abstract
- [S28] Christensen et al. 2019, A study of the impact of data sharing on article citations using journal policies as a natural experiment (PLOS ONE) — https://www.ncbi.nlm.nih.gov/pmc/articles/PMC6919593/ — read in full
- [S29] ESO non-publishing programmes survey (arXiv 1802.03272v2) — https://arxiv.org/abs/1802.03272v2 — abstract
- [S30] ESO non-publishing programmes survey, full text (arXiv 1802.03272v2) — https://arxiv.org/html/1802.03272v2 — read in full
- [S31] Wallis, Rolando, Borgman 2013, If we share data, will anyone use them? (PLOS ONE) — https://www.ncbi.nlm.nih.gov/pmc/articles/PMC3720779/ — read in full
- [S32] Splunk, The State of Dark Data (vendor survey, 2019) — https://www.splunk.com/content/dam/splunk2/en_us/gated/white-paper/the-state-of-dark-data.pdf — read in full
- [S33] IDC/EMC, The Digital Universe in 2020 (2012) — https://www.cs.princeton.edu/courses/archive/spring13/cos598C/idc-the-digital-universe-in-2020.pdf — read in full
- [S34] Wikipedia, Dark data — https://en.wikipedia.org/wiki/Dark_data — passage
- [S35] Omdia/Elastic whitepaper listing, 61% of organizations store telemetry they rarely use — https://www.bankinfosecurity.com/whitepapers/61-organizations-store-telemetry-they-rarely-use-w-16908 — passage
- [S36] Dynatrace, log management research key findings (vendor survey) — https://www.dynatrace.com/news/blog/log-management-research-key-findings/ — passage
- [S37] Coralogix blog, Why are we analyzing only 1% of our logs? (2016-08-09, vendor analysis of log template queries) — https://coralogix.com/blog/why-are-we-analyzing-only-1-of-our-logs — passage
- [S38] OpenAI, Core dump epidemiology: fixing an 18-year-old bug — https://openai.com/index/core-dump-epidemiology-data-infrastructure-bug/ — passage
- [S39] Gelman & Loken 2013, The garden of forking paths (14 Nov 2013 version) — http://www.stat.columbia.edu/~gelman/research/unpublished/p_hacking.pdf — read in full
- [S40] Mertens & Krypotos 2019, Preregistration of analyses of preexisting data (Psychologica Belgica) — https://pmc.ncbi.nlm.nih.gov/articles/PMC6706998/ — read in full
- [S41] Van den Akker, Weston et al. 2021, Preregistration of secondary data analysis (Meta-Psychology 5, DOI 10.15626/MP.2020.2625) — https://open.lnu.se/index.php/metapsychology/article/view/2625 — read in full
- [S42] Wagenmakers, A breakdown of "Preregistration is redundant, at best" (quotes Szollosi et al. preprint) — https://www.bayesianspectacles.org/a-breakdown-of-preregistration-is-redundant-at-best/ — read in full
- [S43] Roodman 2003, Blind analysis in particle physics (arXiv physics/0312102, ar5iv HTML) — https://arxiv.org/abs/physics/0312102 — read in full
- [S44] Golub 2023, critique of blind analysis (arXiv 2311.13542v1) — https://arxiv.org/html/2311.13542v1 — read in full
- [S45] Nosek et al. 2018, The preregistration revolution (PNAS) — https://pmc.ncbi.nlm.nih.gov/articles/PMC5856500/ — read in full
- [S46] Dwork et al. 2015, The reusable holdout (arXiv 1506.02629v1) — https://arxiv.org/abs/1506.02629v1 — abstract
- [S47] Comparison of 193 preregistered vs 193 non-preregistered psychology studies (PMC11335781) — https://pmc.ncbi.nlm.nih.gov/articles/PMC11335781/ — passage
- [S48] Protzko et al. 2023, High replicability of newly discovered social-behavioural findings is achievable (Nature Human Behaviour) — https://www.nature.com/articles/s41562-023-01749-9 — passage
- [S49] W3C PROV-DM — https://www.w3.org/TR/prov-dm/ — passage
- [S50] W3C PROV Primer — https://www.w3.org/TR/prov-primer/ — passage
- [S51] Wilkinson et al. 2016, The FAIR Guiding Principles (Scientific Data) — https://www.nature.com/articles/sdata201618 — passage
- [S52] IEEE RAS, R-Articles information for authors — https://ieee-ras.org/publications/ram/information-for-authors-ram/reproducible-articles-r-articles-short-replication-articles-r-articles-reply-articles — passage
- [S53] NeurIPS paper checklist — https://neurips.cc/public/guides/PaperChecklist — passage
- [S54] Pineau et al., Improving reproducibility in ML research (arXiv 2003.12206v4) — https://arxiv.org/html/2003.12206v4 — passage
- [S55] MLflow Tracking docs — https://mlflow.org/docs/latest/ml/tracking/ — passage
- [S56] DVC docs, dvc.yaml files — https://dvc.org/doc/user-guide/project-structure/dvcyaml-files — passage
- [S57] PyTorch 2.15 docs, Reproducibility notes — https://docs.pytorch.org/docs/2.15/notes/randomness.html — read in full
- [S58] Pham et al. ASE 2020, Problems and opportunities in training deep learning software systems: an analysis of variance — https://www.cs.purdue.edu/homes/lintan/publications/variance-ase20.pdf — read in full
- [S59] Zhuang et al., Randomness in neural network training (arXiv 2106.11872v1) — https://arxiv.org/abs/2106.11872v1 — abstract
- [S60] Henderson et al., Deep reinforcement learning that matters (arXiv 1709.06560v3) — https://arxiv.org/html/1709.06560v3 — passage
- [S61] AMD ROCm Primus, Determinism and reproducibility guide — https://rocm.docs.amd.com/projects/primus/en/latest/_sources/04-technical-guides/determinism-and-reproducibility.md — passage
- [S62] Chen, Zaharia, Zou, How is ChatGPT's behavior changing over time? (arXiv 2307.09009v3) — https://arxiv.org/abs/2307.09009v3 — abstract
- [S63] Scientific American, Yes, AI models can get worse over time — https://www.scientificamerican.com/article/yes-ai-models-can-get-worse-over-time/ — passage
- [S64] Atil et al., LLM stability / non-determinism study (arXiv 2408.04667v5) — https://arxiv.org/abs/2408.04667v5 — abstract
- [S65] OpenAI Cookbook, Reproducible outputs with the seed parameter — https://cookbook.openai.com/examples/reproducible_outputs_with_the_seed_parameter — passage
- [S66] Pimentel et al. MSR 2019, A large-scale study about quality and reproducibility of Jupyter notebooks — https://leomurta.github.io/papers/pimentel2019a.pdf — read in full
- [S67] Hossain & Koop 2025, similarity-based assessment of computational reproducibility in Jupyter notebooks (arXiv 2509.23645v1; cites the Pimentel et al. extended study) — https://arxiv.org/pdf/2509.23645 — passage
- [S68] Trisovic et al., A large-scale study on research code quality and execution (arXiv 2103.12793v1) — https://arxiv.org/abs/2103.12793v1 — abstract
- [S69] Klein et al. 2014, Scholarly context not found: reference rot (PLOS ONE) — https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0115253 — passage
- [S70] MIRRER robotics reproducibility framework (arXiv 2408.04736v1) — https://arxiv.org/html/2408.04736v1 — passage
- [S71] RB2: Robotic manipulation benchmarking with a twist (arXiv 2203.08098v2) — https://arxiv.org/abs/2203.08098v2 — abstract
- [S72] Magnusson et al., Reproducibility in NLP: what have we learned from the checklist? (arXiv 2306.09562v1) — https://arxiv.org/abs/2306.09562v1 — abstract
- [S73] Five-venue code and data sharing study 2014-2024 (arXiv 2606.16974v3) — https://arxiv.org/abs/2606.16974v3 — abstract

## Audit

| Claim | Verdict | Note |
|---|---|---|
| C101 | SUPPORTED |  |
| C102 | SUPPORTED |  |
| C103 | SUPPORTED |  |
| C104 | SUPPORTED |  |
| C105 | SUPPORTED |  |
| C106 | SUPPORTED |  |
| C107 | SUPPORTED |  |
| C108 | SUPPORTED |  |
| C109 | PARTIAL | source shows one camera topic at 30 fps on the old SQLite plugin, not record -a and not 'silent'; narrowed |
| C110 | SUPPORTED |  |
| C111 | SUPPORTED |  |
| C112 | SUPPORTED |  |
| C113 | SUPPORTED |  |
| C114 | SUPPORTED |  |
| C115 | SUPPORTED |  |
| C116 | PARTIAL | Settings page shows disable_git/disable_code default False but save_code default None; narrowed to git-state capture |
| C117 | SUPPORTED |  |
| C118 | SUPPORTED |  |
| C119 | SUPPORTED |  |
| C120 | SUPPORTED |  |
| C121 | SUPPORTED |  |
| C122 | SUPPORTED |  |
| C123 | SUPPORTED |  |
| C124 | SUPPORTED |  |
| C125 | SUPPORTED |  |
| C126 | SUPPORTED |  |
| C127 | SUPPORTED |  |
| C128 | SUPPORTED |  |
| C129 | SUPPORTED |  |
| C130 | SUPPORTED |  |
| C131 | SUPPORTED |  |
| C132 | SUPPORTED |  |
| C133 | SUPPORTED |  |
| C134 | SUPPORTED |  |
| C135 | SUPPORTED |  |
| C136 | SUPPORTED |  |
| C137 | SUPPORTED |  |
| C138 | SUPPORTED |  |
| C139 | SUPPORTED |  |
| C140 | SUPPORTED |  |
| C141 | SUPPORTED |  |
| C142 | PARTIAL | LHCb (C134) selects by trigger, so the shape is not shared by all practices; scoped to robotics, observability, GLP |
| C143 | PARTIAL | 'only in robotics' holds only for the sources read; scoped |
| C144 | PARTIAL | rests on C116, which no longer supports default code capture; narrowed to git state |
| C145 | SUPPORTED |  |
| C146 | SUPPORTED |  |
| C147 | SUPPORTED |  |
| C201 | SUPPORTED |  |
| C202 | SUPPORTED |  |
| C203 | SUPPORTED |  |
| C204 | SUPPORTED |  |
| C205 | PARTIAL | quote found in the PDF text (sec 3.4), relabelled quoted; 'much lower than later figures' not in source, dropped |
| C206 | SUPPORTED |  |
| C207 | SUPPORTED |  |
| C208 | SUPPORTED |  |
| C209 | SUPPORTED |  |
| C210 | SUPPORTED |  |
| C211 | SUPPORTED |  |
| C212 | PARTIAL | source says two years after first publication on the dataset, not after deposit; corrected |
| C213 | SUPPORTED |  |
| C214 | SUPPORTED |  |
| C215 | SUPPORTED |  |
| C216 | SUPPORTED |  |
| C217 | SUPPORTED |  |
| C218 | SUPPORTED |  |
| C219 | SUPPORTED |  |
| C220 | PARTIAL | 'bottleneck was analysis capacity as much as data quality' not in source; replaced by the two-option figure (5%) |
| C221 | PARTIAL | 'archive reuse recovers some of it' and hypothesis-free framing go beyond C201/C219/C220; rewritten to what they show |
| C222 | SUPPORTED |  |
| C223 | SUPPORTED |  |
| C224 | SUPPORTED |  |
| C225 | SUPPORTED |  |
| C226 | SUPPORTED |  |
| C227 | SUPPORTED |  |
| C228 | SUPPORTED |  |
| C229 | SUPPORTED |  |
| C230 | SUPPORTED |  |
| C231 | SUPPORTED | page read (point 5); relabelled quoted; cited URL ?p=1396 now serves the homepage, S37 repointed to the blog post |
| C232 | PARTIAL | omitted C231, the one measured vendor figure; added with what it measures |
| C233 | PARTIAL | 'evidence applies only to archived data' ignored the retained-raw cases C206, C234; rewritten |
| C234 | SUPPORTED |  |
| C301 | SUPPORTED |  |
| C302 | SUPPORTED |  |
| C303 | SUPPORTED |  |
| C304 | SUPPORTED |  |
| C305 | SUPPORTED |  |
| C306 | SUPPORTED |  |
| C307 | SUPPORTED |  |
| C308 | SUPPORTED |  |
| C309 | SUPPORTED |  |
| C310 | SUPPORTED |  |
| C311 | SUPPORTED |  |
| C312 | SUPPORTED |  |
| C313 | SUPPORTED |  |
| C314 | SUPPORTED |  |
| C315 | SUPPORTED |  |
| C316 | SUPPORTED | read in the article PDF (download/2625/2508); cited URL is the landing page, so --quotes reports NOT FOUND |
| C317 | SUPPORTED | read in the article PDF; cited URL is the landing page |
| C318 | SUPPORTED | read in the article PDF; cited URL is the landing page |
| C319 | SUPPORTED | read in the article PDF; cited URL is the landing page |
| C320 | SUPPORTED |  |
| C321 | SUPPORTED |  |
| C322 | SUPPORTED |  |
| C323 | SUPPORTED |  |
| C324 | SUPPORTED |  |
| C325 | SUPPORTED | read in ar5iv HTML; cited URL is the arXiv abstract, so --quotes reports NOT FOUND |
| C326 | SUPPORTED | read in ar5iv HTML; cited URL is the arXiv abstract |
| C327 | SUPPORTED | read in ar5iv HTML; cited URL is the arXiv abstract |
| C328 | SUPPORTED | read in ar5iv HTML; cited URL is the arXiv abstract |
| C329 | SUPPORTED | read in ar5iv HTML; cited URL is the arXiv abstract |
| C330 | SUPPORTED |  |
| C331 | SUPPORTED |  |
| C332 | SUPPORTED |  |
| C333 | SUPPORTED |  |
| C334 | SUPPORTED |  |
| C335 | SUPPORTED |  |
| C336 | SUPPORTED |  |
| C337 | SUPPORTED |  |
| C338 | SUPPORTED |  |
| C339 | PARTIAL | abstract read only: 'Thresholdout' and 'bites where reruns are cheap' not in it; rewritten to the abstract |
| C340 | SUPPORTED |  |
| C341 | PARTIAL | C307/C311 give the no-new-data route (split needs enough data, or analyse all comparisons), not 'expensive runs'; rewritten |
| C342 | PARTIAL | 'labs selected for rigour' not what the source says; replaced by the rigour-enhancing practices it lists |
| C401 | SUPPORTED |  |
| C402 | SUPPORTED |  |
| C403 | SUPPORTED |  |
| C404 | SUPPORTED |  |
| C405 | SUPPORTED |  |
| C406 | SUPPORTED |  |
| C407 | PARTIAL | checklist asks to disclose whether the project needed more compute than reported, not to include it; corrected |
| C408 | SUPPORTED |  |
| C409 | SUPPORTED |  |
| C410 | SUPPORTED |  |
| C411 | SUPPORTED |  |
| C412 | SUPPORTED |  |
| C413 | PARTIAL | W&B/MLflow do capture runtime hardware metrics (C112, C113); 'MLflow tags' not from a read page; rewritten |
| C414 | SUPPORTED |  |
| C415 | SUPPORTED |  |
| C416 | SUPPORTED |  |
| C417 | SUPPORTED |  |
| C418 | SUPPORTED |  |
| C419 | SUPPORTED |  |
| C420 | SUPPORTED |  |
| C421 | SUPPORTED |  |
| C422 | SUPPORTED |  |
| C423 | SUPPORTED |  |
| C424 | SUPPORTED |  |
| C425 | SUPPORTED |  |
| C426 | SUPPORTED |  |
| C427 | SUPPORTED |  |
| C428 | SUPPORTED |  |
| C429 | SUPPORTED |  |
| C430 | SUPPORTED |  |
| C431 | SUPPORTED |  |
| C432 | SUPPORTED |  |
| C433 | SUPPORTED |  |
| C434 | PARTIAL | page read: S67 is Hossain & Koop 2025 citing Pimentel et al. secondhand, not the extended study; relabelled quoted, 'strict comparison' dropped, S67 title fixed |
| C435 | SUPPORTED |  |
| C436 | SUPPORTED |  |
| C437 | PARTIAL | C432 failures are for declared (incl. requirements.txt) deps, not only unpinned; lockfile alone is a pointer; rewritten |
| C438 | PARTIAL | source credits NIST funding (award 70NANB20H199), not affiliation; corrected |
| C439 | SUPPORTED |  |
| C440 | SUPPORTED |  |
| C441 | SUPPORTED |  |
| C442 | PARTIAL | RB2/MIRRER address cross-lab comparison, not months on one robot; extension stated as untested |
| C443 | SUPPORTED |  |
| C444 | SUPPORTED |  |

Label verdict: open — Q4's recommendation for real-robot comparison across months rests on an untested extension of cross-lab evidence ([C442]) with the DUCKIENet counter unread, Q1's tracker overhead is unmeasured, and Q3's preregistration evidence conflicts ([C340] vs [C342]); resolved unfavourably, recommendations 2 and 3 change.
Quote check: Quote check experiment-data-capture-2026-12-06.md: 155 quoted claim(s): 119 found, 9 NOT FOUND, 27 unfetchable, 0 no source

## Disposition

| Recommendation | State | Where |
|---|---|---|
| Захват по умолчанию — широкий, но структурированный: самодостаточная запись прогона на единицу интереса, хранение по классам данных и сроку | deferred | unfiled: решается на /grill механизма экспериментов |
| Запись прогона хранит окружение архивными копиями с хэшами содержимого; для агента — снапшот модели, идентификатор бэкенда и повторы; для робота — перепрогон фиксированного эталона | deferred | unfiled: решается на /grill механизма экспериментов |
| Находка из пост-анализа сырья помечается exploratory и подтверждается свежим прогоном, запечатанной частью выборки, маскированием или анализом всех сравнений | deferred | unfiled: решается на /grill механизма экспериментов |
| Редакция секретов и доступ к сырью решаются до записи | deferred | unfiled: решается на /grill механизма экспериментов |
| Индекс прогонов с описанием важнее объёма хранения | deferred | unfiled: решается на /grill механизма экспериментов |
