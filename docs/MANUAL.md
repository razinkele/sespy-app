# SESPy User Manual

**Version 1.4.2 · December 2026**

SESPy is the Python port of the MarineSABRES Social-Ecological Systems (SES) Toolbox. It helps a facilitator and a group of stakeholders build a causal loop diagram of a marine social-ecological system, typed with the DAPSI(W)R(M) framework, and then interrogate that diagram: which feedback loops it contains, which elements carry leverage, where governance does not reach the pressures it should, how robust the structure is, and what an intervention might propagate into.

This manual has four parts. Part I gets you started. Part II walks through every panel of the app in the order they appear in the navigation. Part III explains the science behind each analysis, including where SESPy departs from the published method. Part IV lists the references. An appendix covers file formats, URL parameters, a glossary and known limitations.

---

## Contents

**Part I — Getting started**
1. What SESPy is
2. The workflow stepper and navigation
3. The sample project
4. Projects: saving, loading, autosave, recovery, language and theme

**Part II — Panels**
5. Project Setup · 6. Stakeholders · 7. Templates · 8. SES Wizard · 9. Edit Data · 10. Response Register · 11. Rate Connections · 12. CLD Visualization · 13. Loop Analysis · 14. Network Metrics · 15. Leverage Points · 16. Factor Quadrant · 17. Boolean & Laplacian · 18. Dynamic Simulation · 19. Behaviour Over Time · 20. Intervention · 21. Food Web · 22. Simplify Network · 23. Import Data · 24. Recent Projects · 25. Export Report · 26. Topbar: Feedback, About, Options, Help

**Part III — Scientific background**
27. DAPSI(W)R(M) typing · 28. Causal loop diagrams · 29. Feedback loops and delay · 30. Centrality and the leverage composite · 31. Vester influence × dependence · 32. Meadows realms and adjusted loop centrality · 33. Social-ecological fit · 34. Governance gap · 35. Governance actor influence and concentration · 36. Cascade vulnerability and the KL early warning · 37. Causal paths · 38. SES subsystem modules (hypermodules) · 39. Uncertainty scoring (D2D) · 40. Loop dominance over time · 41. Signed propagation · 42. Laplacian stability and Boolean attractors · 43. Multi-rater consensus and contested edges · 44. Stakeholder power × interest · 45. Bayesian options: rater posteriors and the path-set belief network

**Part IV — References**
46. Foundations · 47. Literature that shaped v1.0 to v1.7

**Appendix**
A. File formats · B. URL parameters · C. Glossary · D. Known limitations

---

# Part I — Getting started

## 1. What SESPy is

A social-ecological system is a place where people, activities, ecology and governance are bound together by cause and effect. The MarineSABRES project (Horizon Europe) works with such systems in European seas, and its R Shiny SES Toolbox lets stakeholder groups draw the causal structure of their own system as a causal loop diagram (CLD) and analyse it. SESPy is a feature-for-feature Python port of that toolbox, built on Python Shiny, NetworkX and pyvis, with a set of newer analyses added from the 2026 literature (Part III).

Everything in SESPy revolves around one object, the project: a list of **elements** (the nodes of the diagram, each typed with a DAPSI(W)R(M) category) and a list of **connections** (directed causal links, each with a polarity, a strength, a confidence and a delay). All analyses read this object; most never change it.

## 2. The workflow stepper and navigation

![The app at start: workflow stepper across the top, navigation on the left, the CLD panel open](docs/screenshots/full_app.png)

Across the top of the page is a six-step **workflow stepper**. It is a guide, not a gate: every step is clickable and you can jump anywhere at any time.

| Step | Opens | Panels that belong to it |
|---|---|---|
| Setup | Project Setup | Project Setup, Stakeholders |
| Get Started | Recent Projects | Recent Projects |
| Create SES | Templates | Templates, SES Wizard, Edit Data, Response Register, Rate Connections, Import Data |
| Visualize | CLD Visualization | CLD Visualization |
| Analyze | Loop Analysis | Loop Analysis, Network Metrics, Leverage Points, Factor Quadrant, Boolean & Laplacian, Dynamic Simulation, Behaviour Over Time, Intervention, Simplify Network |
| Report | Export Report | Export Report |

Down the left is the **navigation** listing all twenty-one panels. The burger icon collapses it to icons only. Pinned to the bottom of the sidebar, below the navigation, sit three **quick actions**: Save Project, Load Project and New Project (section 4). The app opens on CLD Visualization.

In the top right are four small buttons: **Feedback**, **About**, **Options** and **Help** (section 26). The manual you are reading is the Manual tab of the About dialog.

## 3. The sample project

The app starts with a small demo, *Tuscan Archipelago — minimal demo SES*. It has 17 elements and 20 connections and uses every DAPSI(W)R(M) type except Measures. New Project resets to it, so it is always one click away if you want to try an analysis on known data.

| Type | Elements |
|---|---|
| Drivers | Tourism demand, Seafood demand |
| Activities | Recreational boating, Small-scale fishing, Aquaculture |
| Pressures | Anchor damage, Bycatch, Nutrient enrichment |
| Marine Processes & Functioning | Posidonia meadows, Pelagic fish stocks |
| Ecosystem Services | Coastal protection, Food provisioning, Recreational value |
| Goods & Benefits | Tourism revenue, Fisheries income |
| Responses | MPA enforcement, Mooring buoy program |

Loop Analysis finds five feedback loops in it. The three that close through demand (tourism revenue feeding tourism demand, fisheries income feeding seafood demand) each contain one negative link and are balancing; the fisheries one runs through the delayed link from pelagic fish stocks to food provisioning and is flagged oscillation-prone. The two reinforcing loops both run through the mooring buoy programme, whose response to anchor damage adds a second negative link. Numbers quoted in Part II ("on the sample …") refer to this project.

## 4. Projects: saving, loading, autosave, recovery, language and theme

**Save Project** downloads the current project as a JSON file named `sespy-project-<date-time>.json`. It also clears the autosave. **Load Project** accepts a `.json` project file, validates it (Appendix A) and replaces the current project. **New Project** resets to the sample.

**Autosave** writes the project on every change while it is enabled (Options dialog). Each browser has its own private autosave: the browser keeps a random token in its local storage, and the file is stored under `~/.sespy/autosaves/` keyed by a hash of that token, so other people using the same server never see it. On your next visit from the same browser, if your autosave is less than 24 hours old, a message offers to restore it. Autosaves older than 72 hours are deleted. Saving a project clears the autosave; you can also clear it from Options. With browser storage blocked (for example some private windows) there is no autosave.

**Files from a newer SESPy.** A project file saved by a newer version of SESPy still loads, but the information this version does not understand is left out. A warning says so and names the file format or SESPy version the file needs. Autosave is off for that project. **Save Project** then writes a separate copy named `…-older-format.json`, and leaves your earlier autosave in place: keep your original file and open it in the newer version.

**Reference data.** A project records which R reference data (knowledge base, governance database) its suggestions and report context came from. If you load a project saved with different reference data, a warning says that suggestions and report context may differ, and adds when the original data is not available on this server. Files saved by SESPy 1.16 or later open in 1.15 as files from a newer SESPy (see above).

**Recent Projects** (section 24) lists files opened with Load Project.

**Language and theme** are set in the Options dialog. Nine interface languages are available; the language resets to English at the start of each session unless a `?lang=` URL parameter is used (Appendix B). Two themes exist, Light Marine and Deep Ocean (dark).

**The address bar** tracks the active panel as `?view=<panel>`, so a bookmark or a shared link reopens the same panel. It does not carry project data.

---

# Part II — Panels

Each section below names the panel as it appears in the navigation, then covers purpose, controls, outputs, how to read the result, and caveats. Labels are quoted as they appear in English.

## 5. Project Setup

![Project Setup](docs/screenshots/pims.png)

**Purpose.** Record the project's context: name, demonstration area, focal issue, definition statement and scope. These fields travel with the project file; the report header itself shows only the project name and the last-modified time.

**Controls.** Under "Project information": "Project name", "Demonstration area" (Tuscan Archipelago, Arctic Northeast Atlantic, Macaronesia), "Focal issue" and "Definition statement". Under "System scope": "Temporal scale" (Daily to Decadal), "Spatial scale" (Local to International) and "System in focus". "Save project information" writes all fields at once and stamps the modification time.

**Outputs.** "Last saved at", "Modified at" and "Schema version" under the scope column. Before the first save in a session the first reads "Not saved this session."

**Caveats.** Fields are re-populated whenever a project is loaded, so switching projects refreshes the form. A blank name is stored as "Untitled Project".

## 6. Stakeholders

![Stakeholders](docs/screenshots/stakeholders.png)

**Purpose.** A stakeholder register with a power × interest grid, engagement and communication planning, summary analytics and exports (section 44).

**Controls.** Five tabs. **Register**: "Add / edit stakeholder" with Name, Type, Sector, Contact, Interests, Role, Power (High/Medium/Low), Interest (High/Medium/Low), Attitude, Engagement level and "Roles (D5.4 actor typology)" (any of Inputters, Extractors, Regulators, Affectees, Beneficiaries and Influencers); "Save stakeholder" and "Cancel"; "Edit selected" and "Remove selected" act on the highlighted row of the register table. **Power-Interest Grid** has no controls. **Engagement Planning**: Stakeholder, Engagement method, date, objectives, outcomes, Status, Facilitator, "Add activity". **Communication Plan**: Target audience, Communication type, date, Frequency, key message, responsible person, "Add communication". **Analysis** carries the export buttons: "Download full report (Excel)", "Download Power-Interest grid (PNG)", "Download summary (PDF)".

**Outputs.** The register table, whose Roles column lists each stakeholder's roles. The grid plots every stakeholder with both power and interest set into four quadrants captioned Key players, Keep satisfied, Keep informed and Monitor, followed by a "Grid summary" listing each quadrant's strategy and members and naming anyone not plotted for lack of scores. The engagement and communication logs. The analysis tab shows counts, an engagement-coverage bar and stakeholders by type and sector.

**Reading it.** Key players (high power, high interest) are managed closely; keep satisfied means high power and lower interest; keep informed means lower power and high interest; monitor is the rest.

**Caveats.** Name and Type are required. IDs (SH001, SH002, …) are never reused: the next one comes from a counter saved with the project, so a removed stakeholder's ID stays retired. Stakeholders are also the rater list for Rate Connections (section 11), so register them before rating. The stakeholder register is saved with the project but is not part of the report export.

## 7. Templates

![Templates](docs/screenshots/templates.png)

**Purpose.** Start from a ready-made domain project instead of the sample.

**Controls.** 11 templates in two groups: "MarineSABRES templates" (the 7 curated templates of the R MarineSABRES SES Toolbox) and "SESPy examples" (SESPy's own 4). One card per template with its name, size and description, and a "Load" button. A MarineSABRES card also shows badges for its category, its complexity ("Simple" or "Complex"), its template version and its regional sea, and a collapsed "About this template" section with the template's source and usage notes. A SESPy example shows its demonstration area instead. Loading replaces the current project, so save first if you want to keep your work; the panel says so at the top.

**Shipped templates: MarineSABRES.** R's template names with " (MarineSABRES)" appended, so they never clash with SESPy's examples: Caribbean Island - Comprehensive SES Template (78 elements, 140 connections, Caribbean Sea, complex), Climate Change (25 and 28, Arctic Ocean), Coastal Lagoon (28 and 30, Baltic Sea), Fisheries (26 and 33, Baltic Sea), Offshore Wind Energy (23 and 27, North Sea, complex), Pollution (28 and 29, Baltic Sea), Tourism (26 and 33, Mediterranean Sea). "Coastal Lagoon (MarineSABRES)" is R's aquaculture template: R names it "Coastal Lagoon", and SESPy keeps R's name. The templates are converted from R release v1.33.0: R's Measures appear as Responses, every link keeps its sign, strength and description, and its confidence (kept within SESPy's 1–5 scale); R records no delays, so every link starts as "immediate". The Caribbean template is large; analyses with a node limit say so instead of running, and the Boolean tab falls back to a sampled search because its feedback core is above the exact limit of 20 (section 17).

**Shipped templates: SESPy examples.** Coastal Tourism SES (17 elements, 20 connections, Tuscan Archipelago), Minimal Demo (5 and 6, a positive three-cycle plus a mutually activating pair, useful for learning the analyses), Offshore Wind Farm SES (19 and 21, Macaronesia), Small-scale Coastal Fisheries SES (18 and 22, Arctic Northeast Atlantic).

## 8. SES Wizard

![SES Wizard](docs/screenshots/wizard.png)

**Purpose.** Build a diagram from scratch by answering twelve questions in DAPSI(W)R(M) order, then accept suggested connections.

**Controls.** "Start Wizard". If the project already holds data, a "Start over?" dialog warns that its elements and connections will be deleted: "Yes, start over" clears them and "Cancel" keeps them. A breadcrumb shows the twelve steps: Regional Sea, Ecosystem Type, Countries, Main Issue, then one free-text step each for Drivers, Activities, Pressures, States, Impacts, Welfare and Responses, then Review Connections. Free-text steps take one entry per row with "Add another" and "Remove". "Back", "Next" and, on the last step, "Finish".

The Countries step lists the countries the R app lists for the chosen sea, from its governance database, in two groups: "EU Member States" and "Non-EU Countries". Pick as many as apply; the order you pick them in is kept. Countries and Main Issue can be left empty: "Skip This Question" (or Next with nothing selected) moves on. Changing the sea later drops countries the new sea does not offer.

**Suggestions (knowledge base).** Each free-text step shows up to twelve suggestion buttons above the rows, the same ones, in the same order, that the R app's AI assistant suggests for your sea, ecosystem and countries. A caption names the context, for example "(tailored for Baltic Sea - Coastal lagoon)". Each button carries a badge: **KB** (from R's knowledge database for the sea and habitat), **GOV** (governance, from the selected countries) or **SE** (socioeconomic, from the selected countries); hover it for the source. Clicking a suggestion writes it into the first empty row (adding a row if none is empty) and lights the button; clicking a lit button clears every row holding that text. Typing the same text by hand lights the button too (spaces around the text are ignored, capitals are not). A sea with no knowledge-base contexts (Irish Sea, East Atlantic) gets R's generic suggestions. The suggestions follow R exactly, including the cases where a habitat falls back to another context of the same sea (all Pacific choices use the island/atoll context, for example).

**Outputs.** On the last step a table of "Rule-based suggestions" with source, target, polarity, strength, confidence, rationale and an Accept checkbox per row. The rows are the R app's: the same connection knowledge base, synonym matching and polarity rules score each pair of elements, so the suggestions, their Strength (weak, medium or strong) and their Confidence (1 to 5) match what R shows for the same elements. As in the R app's connection review, each row has a polarity switch (+ or −) and a "Reverse" control that swaps source and target; a changed row reads with neutral wording ("drives/increases" or "affects/reduces") instead of the suggested verb, and Finish saves accepted rows as edited. If an Anthropic API key is configured, a "Generate with Claude API" button adds a second table of model-generated suggestions after a consent dialog that lists exactly which fields are sent. A note under each table says what its numbers are based on: for the rule-based table, R's connection knowledge base (an exact match gives confidence 4, a synonym or keyword match gives 3, and strength is the knowledge base's, otherwise medium); the Claude table has a single "Score" column, the model's own 0 to 1 estimate.

**Reading it.** Each Next writes the entries as typed elements: Impacts become Ecosystem Services and Welfare becomes Goods & Benefits. Finish appends every accepted suggestion as a connection carrying the row's Strength and Confidence (kept when you flip or reverse a row), de-duplicated by source, target and polarity with the higher score winning. The wizard then shows "Your SES is ready" with the element and connection counts, buttons that open CLD Visualization and Edit Data, and "Start over".

**Caveats.** Entries must be non-empty and unique within a step. Text typed into a step is saved by Next; Back discards unsaved text. The country lists are R's: some seas offer different countries than SESPy 1.15 did (for example the Pacific list is the Pacific island states). The step R now calls "Focus Topics" is still "Main Issue" here; neither app uses it for the knowledge-base suggestions. The Claude path is optional and every failure falls back to rule-based suggestions with a message saying so. When no element pair scores at least 0.3 (keyword relevance can pass 0.3 without a knowledge-base match, and the double-negative filter also removes rows) the review step says there are no rule-based suggestions; Finish still creates the elements and connections are then added in Edit Data. The connection knowledge base is recorded in the project's reference-data provenance, like the other R files.

## 9. Edit Data

![Edit Data](docs/screenshots/entry.png)

**Purpose.** Edit the element and connection lists by hand. Every change is visible at once in every other panel.

**Controls.** Under "Elements": "Label", "Type" (the seven DAPSI(W)R(M) types), "Add element", "Remove selected element". Under "Connections": "Source" and "Target" (both start on "— choose —"), "Polarity" (+ reinforcing or − opposing), "Delay" (Immediate, Short, Long), "Add connection", "Remove selected connection". Rows are selected by clicking them in the tables. Under each table, "Edit selected" opens an edit panel for the selected row. An element's panel has Label and Description and, except for a Responses element, its indicator fields: Indicator, Unit, Data source and Policy target (one of five policy targets, or your own text), plus the read-only registry id and version of an element taken from the indicator registry. A connection's panel has its Description. "Save changes" writes the panel and "Cancel" closes it.

**Outputs.** The elements table (id, label, type), the connections table (source, target, polarity, strength, delay) and a status line with the counts and a reminder to use Save Project to write to disk.

**Reading it.** Ids are generated from the type prefix (D, A, P, MPF, ES, GB, R). Removing an element also removes every connection that touches it, so no connection is left dangling; the Response Register's references to it are kept and reported (see Caveats).

**Link rules.** SESPy follows the DAPSI(W)R(M) framework rules used by the R toolbox. When both a source and a target are chosen, "Polarity" is pre-filled with the rule's default for that pair of types: for example Pressures → Marine Processes & Functioning is "−", and Responses → Drivers, Activities or Pressures is "−". You can change it before adding the link; choosing a different source or target pre-fills it again. If the pair is not a standard DAPSI(W)R(M) link (for example Drivers → Goods & Benefits), a yellow note says so. The link can still be added. Elements without a type are never flagged.

**Caveats.** This panel has no strength or confidence inputs. A new connection gets medium strength and confidence 3; those change only through Rate Connections or an import. Source and target must differ, and duplicate connections are refused. Deleting an element that a response measure refers to keeps the reference and warns, naming the measures (section 10). Save on an edit panel writes nothing, and says why, when the record changed since you opened it.

## 10. Response Register

![Response Register](docs/screenshots/responses.png)

**Purpose.** Keep the measures a case study proposes against its problems: what each measure is and targets, how effective and feasible it is expected to be, which problems it addresses, how the measures rank and when they are to be implemented. It ports the Response Register of the MarineSABRES R app and keeps the same data.

**Controls.** Four tabs. **Response Register**: "Add Response Measure" with Response Name and Response Type (both required), Targets, Implementation Status (starts on Proposed), Description, Mechanism of Action, Target Element ID (the project's elements other than Responses; stored IDs that are not offered are kept), Expected Effectiveness, Feasibility, Estimated Cost (1–10, default 5), Responsible Stakeholders and Implementation Barriers. A collapsible "EBM classification and governance" section adds Instrument or measure, EBM type (its choices follow the first, and choosing a management-measure type suggests Targets), Governance level, Competent authority, Legal basis, Paired with (management strategy), Implementing stakeholders (from the register in section 6), PESTLE elements addressed and the eleven EBM tenet ratings. "Save measure" adds the measure or saves an edit; "Cancel" leaves the edit. Under the table, "Edit selected" fills the form from one selected measure and "Delete Selected" removes every selected one. **Impact Assessment**: link a measure to a problem with Select Response, Addresses Problem, Problem Element ID, Impact Strength and Timeframe, then "Add Impact Link"; "Delete Selected" removes links. **Prioritization**: the effectiveness, feasibility and cost weights (0.4, 0.3 and 0.3, each 0–1). **Implementation Plan**: a milestone for a measure with Response Measure, Milestone, Target Date (a year from today), Status and Notes, then "Add Milestone"; "Delete Selected" removes milestones; "Download Response Data (Excel)" exports the register.

**Outputs.** The register table (ID, name, type, target, kind, EBM code, governance level, PESTLE, competent authority, legal basis, effectiveness, feasibility, cost, status, date added). The impact matrix. The ranked table and the effectiveness-versus-feasibility matrix. The implementation timeline. The Excel workbook has the R app's three sheets: Response_Measures (all 34 columns), Impact_Matrix and Implementation.

**Reading it.** A measure's priority score is the R app's weighted sum: effectiveness weight × effectiveness / 3 + feasibility weight × feasibility / 3 + cost weight × (11 − cost) / 10, where High counts 3, Medium 2, Low 1 and anything else 0. A measure without a cost has no score and ranks last. The matrix plots every measure rated High, Medium or Low on both effectiveness and feasibility: top right is high priority, top left effective but difficult, bottom right easy but of limited impact, bottom left low priority.

**Caveats.** IDs run RM001, RM002, … and are never reused: the next one comes from a counter saved with the project. Deleting a measure keeps its impact links and milestones, as the R app does, and the message says how many rows still refer to the deleted measures. Deleting an element on Edit Data (section 9) leaves the register alone too, and warns, naming the measures that still refer to it. Edit keeps every stored value, including values the form does not offer (they appear as extra choices), and filling the form for an edit does not trigger the EBM-type rules. If the record changed under an open edit, for example after a project load or a MosaicSES compartment switch, Save writes nothing and says why. Values are stored as codes and shown in the session language; a tenet rating's source, set by a workshop, is shown read-only.

## 11. Rate Connections

![Rate Connections](docs/screenshots/rate.png)

**Purpose.** Multi-rater elicitation (section 43). Each registered stakeholder records their own view of every connection; a consensus is recomputed and written back so every analysis sees it.

**Controls.** In the sidebar: "Rating as" picks the stakeholder whose rating you are entering, "Show contested only" filters the table to connections whose raters disagree on sign, and "Blind mode (hide others' ratings)" hides the other ratings until you have submitted your own. "Bayesian consensus (posteriors)" adds two columns, P(+) with its 95% credible interval and the most probable strength, weights every rating by its rater's confidence, and switches the contested criterion to "the interval straddles 0.5" (section 45). The stored consensus is not changed. Selecting a row opens "Your rating": Polarity, Strength (Weak, Medium, Strong), Confidence (1 to 5), Delay, "Save my rating" and "Remove mine".

**Outputs.** A count of contested edges, the connections table with the consensus values, the number of ratings, whether you have rated it, and a disagreement marker; and "Current ratings", one line per rater.

**Reading it.** A warning marker in the disagreement column means the raters disagree on the sign; the tilde shows spread in strength or confidence. Consensus polarity and strength are what the diagram, the loops and every metric use.

**Caveats.** Stakeholders must exist in the register before anyone can rate. No structural editing happens here.

## 12. CLD Visualization

![CLD Visualization](docs/screenshots/cld.png)

**Purpose.** The interactive causal loop diagram of the whole project. This is the panel the app opens on.

**Controls.** In the sidebar, "Layout" chooses between "Hierarchical (DAPSI)" and "Physics-based". Hierarchical arranges elements in typed rows, from Goods & Benefits at one end through Ecosystem Services, Marine Processes & Functioning, Responses, Pressures and Activities to Drivers at the other; physics lets a force layout settle. "Node size" and "Label size" scale the drawing. In hierarchical mode, "Direction" (Down-Up, Up-Down, Left-Right, Right-Left), "Vertical (row) spacing" and "Horizontal (node) spacing" tune the grid. "Element types" is a checkbox group over the seven DAPSI(W)R(M) types; unticking one hides those elements. "Fit to view" recentres. The sidebar also shows the counts of nodes and edges and the density; hovering or focusing the ⓘ next to Density explains it (edges ÷ (nodes × (nodes − 1)), from 0 for no links to 1 for every pair linked both ways).

**Outputs.** A legend above the diagram shows the colour and shape of every element type present, and the two link colours: "+ link: more of one leads to more of the other" and "− link: more of one leads to less of the other". Then the diagram; a dashed edge is a delayed link. A thick edge with a warning marker means the raters disagree on its sign (section 11). Clicking a node shows its id below the canvas.

**Reading it.** Colour is type, position is tier in hierarchical mode, dash is delay, thickness is disagreement. Elements that carry no DAPSI(W)R(M) type, for instance themes imported from a QSEM file and left unmapped, are always drawn regardless of the type filter.

## 13. Loop Analysis

![Loop Analysis](docs/screenshots/loops.png)

**Purpose.** Enumerate the feedback loops in the diagram and classify each one.

**Controls.** "Max loop length" (default 6) and "Max loops to find" (default 200) bound the search; "Detect loops" runs it. "Show uncertainty (Monte Carlo)" adds four probability columns computed by resampling the diagram (section 39) with "Monte Carlo samples" draws. "Inspect a loop" picks one loop for the detail view. "Flip signs by rater posterior" makes the Monte Carlo sign flips follow the rater posterior (section 45) instead of the confidence heuristic.

**Outputs.** The "Classification" block counts Reinforcing, Balancing and Oscillation-prone loops. The "Detected feedback loops" table lists every loop with its behaviour, whether it is delayed, its type, length and path; a warning marker after the behaviour means one of its edges has a contested sign. With uncertainty on, the columns "Existence %", "Reinforcing %", "Balancing %" and "Contested" appear. "Selected loop" shows the chosen loop as a small diagram with its path spelled out.

**Reading it.** A loop is reinforcing when it has an even number of negative links and balancing when the number is odd (section 29). Oscillation-prone marks a balancing loop that contains a delayed link. The caption says it plainly: this is a structural signature, not a simulation, and actual behaviour depends on gains and delay magnitudes the diagram does not carry.

**Caveats.** Any edit to the project clears the detected set; run "Detect loops" again. Dense diagrams can have more loops than the cap; when that happens other panels that sum over loops say so (section 15).

## 14. Network Metrics

![Network Metrics](docs/screenshots/metrics.png)

**Purpose.** Centrality rankings plus six SES-specific structural diagnostics, stacked in one page.

**Controls.** "Metric" chooses among Degree, Indegree, Outdegree, Betweenness, Closeness, Eigenvector and Pagerank (the labels are spelled as shown); a line under the choice explains what the selected metric measures. "Rows in the ranking table" sets the length of the Top-ranked elements table.

**Outputs, top to bottom.**

1. **Top-ranked elements**, the table for the chosen metric.
2. **Distribution**, a histogram of the chosen metric.
3. **Network sized by metric**, the diagram with node size proportional to the metric.
4. **Social-ecological fit** (section 33). A sentence saying what the number measures, the number, and a caption of the form "x of y edges cross the social–ecological boundary".
5. **Governance gap** (section 34). A sentence saying what the number measures, the pressure-gap fraction, how many pressure nodes lack a direct governance response, and any governance elements with no path into the ecological subsystem. Five plain-language messages cover the degenerate cases, from "not enough structure" to "model is largely untyped — map themes to DAPSI(W)R(M) first".
6. **Governance actor influence** (section 35). A one-line verdict, either "Governance influence is distributed across n actors" or "concentrated in <actor>", with the dominant actor's share and the normalised entropy. Below it, a table of governance elements with betweenness, eigenvector, PageRank and the composite influence.
7. **Cascade vulnerability** (section 36). Button-gated: press "Run cascade analysis". The result names the cascade threshold node, names the early-warning node with both step numbers, and lists every removal step with the surviving connected fraction, the surviving loop count, the single-step drop and the KL divergence.
8. **Causal pathways** (section 37). Button-gated: choose "From" and "To", press "Trace paths". The result counts positive, negative and ambiguous paths, names the strongest positive and the strongest negative route, says when both signs connect the pair, and counts the disjoint routes among the paths listed. A table lists the paths strongest first with "Score", "Links", "Sign", "Weakest link", "Delays" and "Min. confidence". "Download paths (CSV)" saves the full list; "Test robustness" runs 500 perturbed versions of the network in the background and adds, for each path, how often it stays the top route of its sign, keeps its sign and survives, plus the links whose uncertainty most often changes the top route.
9. **SES subsystem modules** (section 38). Button-gated: press "Detect subsystem modules". The result counts modules, gives the share of typed elements that belong to one, and lists each module with its tier composition and member labels.

![Cascade vulnerability block after running](docs/screenshots/metrics_cascade.png)

**Reading it.** On the sample: fit 0.40 (8 of 20 edges cross the boundary), a governance gap of 0.33 (one of three pressures uncovered), governance concentrated in the mooring buoy programme, the cascade threshold at step 1 (Posidonia meadows) with the KL departure at step 7.

**Caveats.** The three button-gated blocks are cleared by any project change and must be re-run. Each block has its own idle hint so a blank block is never silent.

## 15. Leverage Points

![Leverage Points](docs/screenshots/leverage.png)

**Purpose.** Rank elements by a composite centrality score and place each one on the Meadows ladder of intervention depth.

**Controls.** "Rows in the ranking table"; "Show uncertainty (Monte Carlo)" with "Monte Carlo samples".

**Outputs.** "Highest leverage elements": rank, id, label, type, realm (Parameters, Feedbacks, Design, Intent), ALC and the leverage score. With uncertainty on, a 95% confidence interval and an "unstable" flag per element. "Network sized by leverage" draws the diagram with node size proportional to the score.

**Reading it.** Score is the sum of standardised betweenness, eigenvector and PageRank (section 30). Realm is the Meadows level an intervention at that element would act on; an Activity that sits inside a detected feedback loop is placed in Feedbacks rather than Design, so two Activities can differ (section 32). ALC sums the signed strength of every loop the element sits in: positive is amplifying, negative is damping, zero means it is on no loop. It is not on the same scale as the leverage score beside it.

**Caveats.** When the model has more feedback loops than the detection limit, the ALC column is hidden and a line explains why: a score summed over a partial loop set is not reproducible.

## 16. Factor Quadrant

![Factor Quadrant](docs/screenshots/quadrant.png)

**Purpose.** Vester's influence × dependence classification of every element (section 31).

**Controls.** "Cross-hair split": Mean or Median.

**Outputs.** "Influence × Dependence map", a scatter with dependence on the horizontal axis and influence on the vertical, split into four quadrants: Active / Driving (top left), Critical / Ambivalent (top right), Buffering / Inert (bottom left), Reactive / Dependent (bottom right). Points are coloured by type and labelled. "Factor classification" tabulates rank, influence, dependence and quadrant.

**Reading it.** Active factors are the best levers: they drive much and are driven little. Critical factors are powerful but feed back on themselves, so pushing them has side effects. Reactive factors are outcomes and good indicators. Buffering factors are low priority. Magnitude only: reinforcing and opposing links both count, so read net direction from the diagram itself. When the influence distribution is hub-skewed the panel suggests the median split.

**Caveats.** With an empty or perfectly uniform diagram the plot says so instead of drawing a meaningless cross-hair.

## 17. Boolean & Laplacian

![Boolean & Laplacian](docs/screenshots/boolean.png)

**Purpose.** Two structural stability views of the signed adjacency matrix (section 42).

**Controls.** "Laplacian direction" (columns, in-degree, or rows, out-degree) and "Run analysis". There is no node-limit control: the limit is fixed and applies to the feedback core (below), not to the whole network.

**Outputs.** The "Laplacian" tab shows the eigenvalue spectrum as a bar chart and a definition list with spectral radius, algebraic connectivity and a stability class. The "Boolean attractors" tab first shows "Computing attractors…" while the search runs in the background, then a header line such as "17 nodes · 16 in the feedback core · basin sizes exact": the size of the network, the size of its feedback core, and whether the basins are exact or estimated from random starts. Below it is a table with one row per attractor: type (fixed or cyclic), period, basin fraction (%), basin size (exact basins only) and a representative state (a string of 0s and 1s, one per element, with "+ k more" for the rest of a cycle). The table shows at most 100 attractors, those with the largest basins; when more were found, a note under it says how many.

**The feedback core.** Only the elements that lie on a feedback loop, or between two loops, decide where the system settles. Elements upstream of every loop settle to a fixed pattern, and elements only downstream of loops just follow the loops. SESPy therefore searches every on/off state of the feedback core exhaustively and rebuilds the full attractors from it, so the size of the whole network does not limit the exact search. The exact limit is 20 elements in the feedback core. A network with no feedback loop at all has an empty core.

**Sampled fallback.** When the feedback core has more than 20 elements (the Caribbean template's core has 64), the tab says "The feedback core has 64 nodes, above the exact limit of 20. Showing a sampled search instead." It then runs the whole network from 2000 random start states (seed 0, at most 1000 steps each) and lists the attractors those trajectories reached, with the number of hits and the basin fraction (%), but no basin size. A note gives the arguments and how many trajectories did not settle. These values are fixed and cannot be changed in the app. Rare attractors may be missed, and the basin fractions are estimates. Networks above 200 elements get no Boolean search (the Laplacian tab still works).

**The all-off result.** When the only attractor is the state with every element off, the tab shows the sentence "Without external drivers, no feedback loop keeps any element active: every state settles to all elements off." instead of a one-row table. This is what the sample project gives (17 elements, 16 in the feedback core). It is a result, not an error: in this rule set an element switches on only when its weighted inputs sum to more than zero, and an element with no inputs stays off, so without a self-sustaining reinforcing loop all activity dies out.

**Reading it.** The Laplacian spectrum characterises how perturbations spread; the algebraic connectivity is the second-smallest eigenvalue. The stability class says whether the diagram is in one piece when link directions are ignored ("connected") or in several ("disconnected"). The two can differ: links have a direction here, so a diagram in one piece can still have a connectivity of zero, for example, with the default direction, when it has two drivers. Boolean attractors are the states or cycles the system settles into when every element is on or off and updates by the sign of its inputs. A large basin means many starting states end there. Several attractors mean the system can settle into alternative states depending on where it starts.

**Caveats.** The 200-element message suggests Simplify Network, but that panel is preview-only (section 22); to analyse such a network you have to reduce the project in Edit Data. Results are marked stale after any edit until re-run.

## 18. Dynamic Simulation

![Dynamic Simulation](docs/screenshots/simulation.png)

**Purpose.** Iterate the signed, strength-weighted adjacency matrix from an initial state, and repeat under random perturbation.

**Controls.** "Simulation controls": "Iterations" (50 to 2000), "Initial state" (Zeros, Random Gaussian, Uniform 1.0), "Show loop dominance", "Seed (optional)", "Run simulation". "Monte Carlo controls": "Number of simulations", "Perturbation kind" (uniform ±20%, sign flip 10%, Gaussian σ = 0.1), seed, "Run Monte Carlo".

**Outputs.** "Trajectories" plots every element over the iterations. With loop dominance on, the background is shaded by the loop that carries most of the activity at each step and a list of dominance shifts follows (section 40). "Final state" is a bar chart of the last iteration. "Monte Carlo" reports how many runs completed, a per-element table of mean, standard deviation and the 5th and 95th percentiles, and a grid of histograms.

![Monte Carlo tab](docs/screenshots/simulation_montecarlo.png)

**Reading it.** This is a linear iteration, not a calibrated model. Trajectories that grow without bound mean the structure amplifies; decaying ones mean it damps. Loop dominance attributes activity to loops; the caption reminds you that a share is an attribution, not proof of cause, and that timing depends on the initial state.

**Caveats.** With loop dominance on, a run that diverges beyond floating-point range or decays to exactly zero is truncated at that step and a message says so. Results are marked stale after any edit.

## 19. Behaviour Over Time

![Behaviour Over Time](docs/screenshots/bot.png)

**Purpose.** Attach a time series to an element and look at its trend.

**Controls.** "Element"; "Data source" (Manual entry, CSV upload, ISA-derived demo). Manual entry takes a year and a value with "Add point". CSV upload expects columns Year and Value. Demo mode fabricates a series from the element and draws a DEMO DATA watermark. "Year range", "Show trend line", "Show moving average" and its window.

**Outputs.** "Time series" plots the values with a dashed trend and a moving-average line, followed by mean, standard deviation, minimum, maximum and trend slope. "Data" shows the points and offers "Download CSV".

**Caveats.** Series live in the session only. They are not part of the project file and are lost on reload. If the element is deleted elsewhere the data is cleared.

## 20. Intervention

![Intervention](docs/screenshots/intervention.png)

**Purpose.** Three what-if tools: remove elements and watch centrality shift, inject influence at one element and follow how far, how fast and with what sign it spreads (signed propagation, section 41), and ask a Bayesian belief network how likely a change at one element makes a change at another (section 45).

**Controls.** "Remove these nodes" (multi-select), "Metric", "Reset (no ablation)". In "Signed propagation": "Intervention (source)"; "Settings", a choice of three presets, "Interactive (1,000 tokens)" (the default), "Report (10,000 tokens)" and "Equal links, no decay (Donlan et al. 2026)"; "Advanced settings", collapsed, with "Steps" (2–20), "Decay per step" (0–1), "Stop chance per step" (0–0.5) and "Link choice" ("By link strength" or "Equal"); and "Run propagation". Choosing a preset sets the advanced controls; editing them afterwards shows "Settings: Custom" and keeps the preset's token count. Below a result: "Download propagation (CSV)" and "Estimate uncertainty". In "Bayesian inference (path set)": "From", "To", "Also high" and "Also low" (extra evidence on elements of the causal paths), "Query" (forward: the source is high; diagnostic: the target is high), "Link probabilities from rater posteriors", "Run inference".

**Outputs.** "Most-affected elements" lists the fifteen largest before/after changes of the chosen metric. "Network with ablation" greys out the removed elements and tints survivors by whether they gained or lost influence. "Signed propagation" reports where the injected influence ended up (decayed, stopped, absorbed at dead ends or still moving), a table of the reached elements with "Element" (the id and label, as in the pickers, for example "A001 · Recreational boating"), "Reach", "Median first step", "+ share", "− share", "Net mass" and "Sign", and a bar chart of the reach of the twelve most-reached elements, each bar split into its positive and negative parts. "Estimate uncertainty" adds two columns, "Reached in % of variants" and "Sign holds in %". "Bayesian inference" reports the number of causal paths used, the focus element's baseline and posterior probability of being high, any links cut to break cycles, and a table of baseline, posterior and change for every element on the paths. The summary also lists the evidence used and any picked element that lies outside the paths, and an "Effect per route" table gives, for each causal path on its own, the baseline, posterior and change of the focus element.

![Bayesian inference with extra evidence and the per-route table](docs/screenshots/intervention_bbn.png)

**Reading it.** Tokens leave the source along outgoing links, more often along stronger ones, flip sign on a negative link, and lose part of their weight at every step. "Reach" is the share of tokens that visited an element (0 to 1), "Median first step" how soon they got there, and the two shares how the weight that arrived splits into positive and negative. "Sign" is "+" or "-" only when the signed weight is clearly away from zero, and "~" otherwise. The random draw is fixed, so a run is reproducible, and runs from different intervention points share the same random numbers, which narrows but does not remove chance differences between them. The numbers are still estimates from random walks, though: small differences between elements can be sampling noise, which is why the Sign column rules "~" within noise. The uncertainty columns come from 200 versions of the network in which uncertain links drop out or flip: "Reached in % of variants" is how often the element is reached at all, and "Sign holds in %" how often it keeps the sign of the uncertainty run's own baseline (at most 1,000 tokens), which is the sign shown unless the Report preset's larger run rules otherwise, in which case the cell reads "—". Treat the result as a structural simulation under the stated settings, not a forecast or an effect size.

**Caveats.** The propagation runs on the model with the removals above applied: a removed element is never reached, and a removed source reaches nothing. Any change to the model, the removals, the source or the settings clears the previous result and its uncertainty. The uncertainty run uses at most 1,000 tokens per version, so under the Report preset it is measured against its own 1,000-token run (section 41). The belief network covers only the acyclic paths between the two chosen elements, not the whole diagram, and needs the optional pgmpy package. Picking the same element as both high and low, or against the query preset, is a conflict: it is reported and nothing is computed.

## 21. Food Web

**Purpose.** Find the trophic levels and the keystone species of the food-web part of a model: which species sit where in the chain from producers to top predators, and which ones the rest of the web leans on most.

**Controls.** "Members" in the sidebar lists the MPF elements (marine processes and functioning); tick the ones that belong to the food web. "Select all MPF" ticks every MPF element and "Clear" unticks them all. Under "Feeding links", each connection between two members has a choice: blank, or "B eats A" in either direction (the prey is the species that is eaten, the predator the one that eats it). Where two members are joined by opposite two-way links, the panel suggests which one eats which; "Accept" on a suggestion marks that link and ticks both species as members. "Accept all" accepts every suggestion, and first lists the species it will add as members, which you confirm before anything changes; it is shown only while there are suggestions.

**Outputs.** A table with one row per member and these columns. "Trophic level" is 1 for a basal species (one with no prey), otherwise 1 plus the strength-weighted mean level of its prey; a species that eats itself counts that in its diet, and the cell shows "—" when the species has no feeding path down to a basal species. "Role" is one of three: "Basal (no prey marked)" for a species that has predators but no prey marked (check that it really is a producer and not a link you have not marked yet), "Consumer" for a species with prey, and "Not placed (no feeding links marked)" for a member none of whose links is marked as feeding. "K" is Jordán's keystone index, the sum of a bottom-up part (what the species gives to the web through its predators) and a top-down part (what it takes through its prey); the two parts are also shown. "Topological importance" counts how strongly the other members are tied to the species within three steps. "Impact" is the expected number of other members reached when a change at the species spreads by signed propagation; where two species eat each other, the two links combine into one net effect. "Negative share" is the part of that reach that arrives with a negative sign, and shows "—" when the species reaches no other member. The strongest rows are shaded (a screen reader hears "top K" or "top impact" after the name). The table cannot be sorted in this version; sort the CSV instead. A chart places each member by trophic level, with arrows from prey to predator, and larger red dots for the top keystone and impact species. "Download CSV" saves the table with English column names and unrounded values. The chart and "Download CSV" appear only once there are results.

**Reading it.** When the feeding links form a loop (for example two species that eat each other), K is computed after removing the links that close the loop, and a note under the table says so. Levels and K describe the structure you marked, not measured biomass or flows. The Export Report panel adds a "Food web" section with the same table whenever at least one feeding link is marked.

**Caveats.** Food-web marks are stored in the project: a ticked member and a feeding link both count. A model with any mark is saved in a format that older SESPy versions warn about when they open it; models without marks are saved as before and are unaffected. To remove every mark, untick all members and also set every feeding link to "—". Unticking a member keeps the marks on its links (they are only hidden), so tick the members again, set their links to "—", then press "Clear". The panel needs at least one marked feeding link before it shows results. Results are recomputed after every edit; on a large web (about 60 members) that takes about 1.5 seconds.

## 22. Simplify Network

![Simplify Network](docs/screenshots/simplify.png)

**Purpose.** Preview a reduced diagram.

**Controls.** "Reduction mode": "By minimum strength" with "Keep edges at least" weak, medium or strong, or "Top N edges" with "Keep top N". "Drop now-isolated nodes".

**Outputs.** "Summary" shows elements and connections before and after; "Simplified network" draws the result.

**Caveats.** This panel is preview-only. Nothing is written back to the project and no other panel sees the reduction. To actually shrink a project, delete elements or connections in Edit Data.

## 23. Import Data

![Import Data](docs/screenshots/import.png)

**Purpose.** Bring a diagram in from an Excel workbook or from a QSEM model file.

**Controls.** A file input accepting `.xlsx`, `.xls`, `.qsem` and `.json`. "Assign DAPSIWRM types (QSEM only)" opens a mapping table from QSEM themes to DAPSI(W)R(M) types with heuristic suggestions pre-filled; a theme can be left untyped. "Load into project" commits.

**Outputs.** A preview of the parsed workbook (elements, connections, types) or a list of validation errors.

**Reading it.** An Excel workbook needs an Elements sheet with id, label and type, and a Connections sheet with source and target; names are matched case-insensitively. A `.qsem` file is the JSON node-and-link graph exported by the QSEM app.

**Caveats.** A `.json` uploaded here is read as QSEM, not as a SESPy project. To reopen a saved project use Load Project in the quick actions.

## 24. Recent Projects

![Recent Projects](docs/screenshots/recent.png)

**Purpose.** Reopen a recently loaded project.

**Outputs.** One card per entry with name, element and connection counts, timestamp and path, with "Load" and "Remove". Up to ten entries are kept per browser, under `~/.sespy/recent/` (keyed the same way as the autosave).

**Caveats.** Only Load Project adds entries, and the path recorded is the browser upload's temporary copy, so entries can disappear when that copy is cleaned up. Save Project is a browser download and does not add an entry.

## 25. Export Report

![Export Report](docs/screenshots/report.png)

**Purpose.** Produce a shareable document.

**Controls.** "Download HTML", "Download PDF", "Download Word", and the "Include Regional Context" checkbox (on by default).

**Outputs.** A live preview of the report. The document contains a summary (elements, connections, loops, density), the element-type counts, the first twenty feedback loops, the top five elements for each centrality metric, and the top ten leverage points. When the project has a regional sea and an ecosystem type (the SES Wizard sets both) and the checkbox is on, a **Regional Context** section follows the title block, with the R app's content: the site's ecological context and its key DAPSI(W)R(M) elements from the knowledge base (relevance 0.8 and above), the scientific evidence the knowledge base holds for your connections (rationale, references, time lag, reversibility), the relevant governance frameworks for the sea, and the country-specific governance groups. A sea without knowledge-base contexts (Irish Sea, East Atlantic) gets the governance part only.

**Caveats.** PDF needs WeasyPrint installed (`pip install sespy[pdf]`); HTML and Word always work. The Regional Context section is in English in every language, as in the R app, and leaves out R's regional recommendation lines (planned with the report-preparation work). The report does not include stakeholders, the quadrant, Boolean or simulation results, or Behaviour Over Time series.

## 26. Topbar: Feedback, About, Options, Help

**Feedback** opens a form with a message, a rating (how useful the tool is, 1–5, which helps the developers prioritise; a line under the slider says so) and a category, and lists the ten most recent entries. Entries are stored on the server.

**About** has three tabs: an overview of the app (it shows the app version, "SESPy app", and the version of the sespy library it runs on), this manual, and the changelog. The overview ends with **Reference data**: one line per R data file the app reads (the knowledge base and the governance database), saying whether it is the copy shipped with SESPy ("vendored") or the R app's live file on the server ("shared"), which R release it matches, and the first characters of its hash.

**Options** sets the theme, the language and autosave, shows when the last autosave happened, and can clear the autosave.

**Help** opens a side panel on the right that stays open while you work. It holds a one-paragraph summary of the workflow, a pointer to this manual, and the manual section for the panel you currently have open, with its screenshot. A link at the bottom opens the full manual in the About dialog.

---

# Part III — Scientific background

Each section says what the idea is, how SESPy computes it, where SESPy departs from the source, and how to read the number on screen.

## 27. DAPSI(W)R(M) typing

DAPSI(W)R(M) (Elliott, Burdon and Atkins, 2017) refines the older DPSIR chain for marine management. Drivers of basic human need require Activities, which exert Pressures, which change the State of the natural system (Marine Processes & Functioning in SESPy), which alters the Impacts on human Welfare (Ecosystem Services and Goods & Benefits), which call for Responses as Measures. SESPy uses the framework as a node typology: every element carries one of seven types, and several analyses partition the diagram by tier on that basis. Two partitions are in use, and they differ by design. The social-ecological fit metric (section 33) uses a two-way split: Pressures, Marine Processes & Functioning and Ecosystem Services are ecological; Drivers, Activities, Goods & Benefits and Responses are social; Measures is left out. The subsystem-module detection (section 38) and the governance diagnostics (sections 34 and 35) use a three-way split with the same ecological set, a social tier of Drivers, Activities and Goods & Benefits, and a governance tier of Responses and Measures. In the governance-gap test the pressures are the ecological targets that governance is expected to reach.

## 28. Causal loop diagrams

A CLD is a directed graph whose edges say "a change in A causes a change in B". SESPy stores four attributes on each edge. **Polarity** is + when B moves the same way as A and − when it moves the opposite way. **Strength** (weak, medium, strong) is a coarse weight used by the simulation and the simplifier. **Confidence** (1 to 5) records how sure the group is. **Delay** (immediate, short, long) records whether the effect lags. The diagram is qualitative: it has structure and sign but no calibrated equations, and every analysis in SESPy respects that limit. Signed, weighted edges of this kind are also the substance of fuzzy cognitive maps (Kosko, 1986), which is why a numeric edge weight in an imported workbook is mapped to a signed strength. The QSEM framework (Hulme, Radley and Brown, 2025) formalises structural analysis of exactly such diagrams, and SESPy's factor quadrant, multi-rater elicitation and `.qsem` import follow its conventions.

## 29. Feedback loops and delay

A feedback loop is a directed cycle. Its polarity is the product of its edge polarities: an even number of negative edges gives a **reinforcing** loop, which amplifies change, and an odd number gives a **balancing** loop, which counteracts it. SESPy enumerates simple cycles up to a length bound and a count cap, then classifies each. A balancing loop that contains a delayed edge is additionally flagged **oscillation-prone**, the classic system-dynamics signature of overshoot when a correction arrives late (Sterman, 2000). The flag is structural. Whether oscillation actually occurs depends on gains and delay lengths the diagram does not contain, and the panel says so.

## 30. Centrality and the leverage composite

Three centralities from network science are combined. **Betweenness** counts how often an element lies on shortest paths between others, so it finds brokers. **Eigenvector centrality** scores an element by the scores of its neighbours, so it finds elements embedded in influential clusters. **PageRank** is the stationary distribution of a random walk with restarts, so it finds elements that accumulate influence along directed paths. Each is standardised to a z-score across the whole diagram and the three are summed; the sum is the leverage score. The same composite, restricted to governance elements, is the actor-influence score in section 35, so the two panels agree by construction. Ratnayake et al. (2026) use degree, betweenness and eigenvector centrality in the same way to identify influential elements in a participatory social-ecological map.

## 31. Vester influence × dependence

Frederic Vester's sensitivity model classifies the variables of a system by their **active sum** (how much a variable influences the others, the row sum of the influence matrix) and **passive sum** (how much it is influenced, the column sum). Plotting one against the other and splitting at a cross-hair yields four classes. Active variables drive the system and are the best levers; critical variables are strongly connected in both directions and behave unpredictably when pushed; reactive variables are indicators; buffering variables are inert. SESPy weights each edge by its strength rank (weak 1, medium 2, strong 3) times its confidence (1 to 5), ignores sign, sums outgoing edges for influence and incoming edges for dependence, and offers a mean or median split. The median split is suggested when the influence distribution is hub-skewed, because one dominant element then drags the mean cross-hair away from the bulk of the points.

## 32. Meadows realms and adjusted loop centrality

Donella Meadows (1999) ranked twelve "places to intervene in a system" from shallow (parameters) to deep (the paradigm the system arises from). Abson et al. (2017) grouped them into four realms: **parameters**, **feedbacks**, **design** and **intent**. SESPy assigns a realm to each element from its DAPSI(W)R(M) type, with one structural refinement: Pressures, Ecosystem Services and Goods & Benefits are parameters; Marine Processes & Functioning is feedbacks; Activities and Responses are design, except that an Activity inside a detected feedback loop is promoted to feedbacks; Drivers are intent; Measures carries no realm. The realm column was added after García et al. (2026), and the loop-aware promotion after Geekiyanage et al. (2026) and Brons et al. (2026). This is an operationalisation motivated by those papers, not a method they publish, and the manual states it as such.

**Adjusted loop centrality (ALC)** is named after Rozhkov, Zellner and Murphy (2025). The published formula was not reachable in full, so SESPy's version is a documented reconstruction: for each element, sum the signed gain of every detected feedback loop it lies on. A positive ALC means the element mostly sits in amplifying loops and a negative one in damping loops; zero means either that it is on no loop or that its amplifying and damping loops cancel. The paper's distinction between loops an element initiates and loops it merely reinforces is not implemented. Because ALC is a sum over loops, it is hidden when the loop enumeration hit its cap.

## 33. Social-ecological fit

Fang, Wang and Duan et al. (2026) evaluate whether the pattern of governance interactions matches the pattern of ecological interactions in a watershed. SESPy takes the simplest structural reading: partition elements into social and ecological subsystems by type and report the fraction of edges that cross the boundary. A higher fit means the diagram couples the two subsystems more densely. It says nothing about whether the coupling is the right one, which is what the next two diagnostics probe.

## 34. Governance gap

Fraga, Defeo and Borthagaray et al. (2026) map governance gaps in a newly designated marine protected area by asking which ecological components no governance actor reaches. SESPy operationalises the idea as a directed coverage test. A **pressure** is covered when a governance element (Response or Measure) has a direct edge into it. The headline is the fraction of pressures left uncovered. A governance element with no directed path into the ecological subsystem at all is reported as an orphan. The test is over Pressures only because pooled or undirected variants scored a healthy demo model badly on topology alone.

## 35. Governance actor influence and concentration

Senghor and Schlüter (2026) show, for two Senegalese fisheries, how hierarchical versus distributed power among governance actors shapes outcomes. SESPy's **actor influence** table is the leverage composite of section 30 restricted to governance elements, computed on the full diagram so cross-boundary influence counts, and sorted. The **concentration** verdict summarises the spread. Influence scores are turned into shares with a softmax, then Shannon entropy (normalised by its maximum), the Gini coefficient and the dominant actor's share are reported. Heredia, Chalcobsky and Fracchia (2026, preprint) tie polycentric governance, several actors of comparable weight, to four decades of resilience at Península Valdés; the verdict sentence reads "distributed" when normalised entropy is at least 0.5 as displayed, else "concentrated in <actor>". Softmax was chosen over min-shifted normalisation because the latter pins the weakest actor's share to zero and would call every two-actor model fully concentrated.

## 36. Cascade vulnerability and the KL early warning

Liu, Li and Zhao et al. (2026) remove nodes from a land-use transition network in order of importance and show that ecological vulnerability responds non-linearly, with thresholds. SESPy removes elements in descending leverage order, up to twenty removals, and tracks, after each removal, the largest weakly connected component as a fraction of the original element count and the number of surviving feedback loops. The **cascade threshold node** is the removal that caused the largest single-step drop in connectivity. Both it and the early-warning node are chosen among the removals actually made, and the caption states how many of the elements were removed.

Kraehling (2026, preprint) proposes an earlier signal: the Kullback–Leibler divergence between successive degree distributions accelerates before connectivity collapses. SESPy computes a smoothed divergence at each step and names the **early-warning node** as the first step whose divergence exceeds twice the median of all earlier steps, with at least two earlier steps required. One limitation must be stated plainly. The rule cannot fire before step 3, and removal runs in descending leverage order, so on hub-shaped models the connectivity collapse is step 1 and the departure can only follow it. On the sample the threshold is step 1 and the departure is step 7. The panel prints both step numbers so a post-threshold departure is never mistaken for a precursor; the signal earns its name when the collapse comes late in the removal order.

## 37. Causal paths

Benito, Aguilar and Ramírez (2026) explain fuzzy cognitive maps by tracing causal chains and their temporal evolution. SESPy implements the static layer: all simple directed paths from one element to another, bounded in length and count, each annotated with its compound polarity, the product of its edge polarities. Counting positive, negative and ambiguous paths answers "how does A influence B, and do the routes agree?". The temporal layer of the paper is out of scope. The panel enumerates paths of up to 8 links and stops after 100.

**Score.** Each path gets score = (product of its link weights) × e^(−0.2 × (links − 1)), with weak 0.30, medium 0.55 and strong 0.80 (the link weights of the belief network in section 45; a link with no or an unknown strength counts as medium). A single strong link scores 0.80, and every extra link costs a factor of e^(−0.2) ≈ 0.82 on top of its own weight. Paths are listed by score, highest first; equal scores fall back to fewer links, then to the element ids. The score ranks structural routes by how strong and short they are; it is not an effect size and does not predict how much the target changes.

**Weakest link, delays and confidence.** For every path the table names the weakest link (the lowest strength; ties go to the lowest confidence, then to the link nearest the source), with its strength and confidence. "Delays" counts the path's links by delay level: immediate, short and long. An empty delay, 0 or a "no delay" word such as none, no, n/a, instant, now or - counts as immediate, any other number or free text as short, and only a stored "long" counts as long. "Min. confidence" is the lowest link confidence on the path (1–5; a missing value counts as 3). When two connections join the same pair of elements, the last one supplies polarity, strength, confidence and delay together.

**Route summary.** The strongest positive route is the top-scoring path of sign +, and the strongest negative route the top-scoring path of sign −; ambiguous paths are never chosen, and "none" means that sign has no path. When positive and negative routes both connect the pair, the panel says so: the net effect depends on which dominates. Redundancy counts disjoint routes among the paths listed, taken greedily strongest first, once for routes that share no link and once for routes that share no intermediate element (a direct link has none, so it counts in both). It is a lower bound on the true number. If the enumeration hit the 100-path limit, every ranking covers only the paths found, and the panel adds "Ranked among the first n paths found; a stronger path may exist beyond them."

**Robustness check.** "Test robustness" re-runs the path search on 500 perturbed versions of the network (seed 0, so the same model always gives the same answer) in the background. In each version every link may drop out, with probability 0.5 × (5 − confidence)/4, and a link that stays may flip its sign with the same probability; a confidence-5 link is never perturbed, and strengths are not redrawn. For each path the table reports the share of versions in which it is the top route of its sign with its original sign ("Top route of its sign (%)"), keeps its sign ("Keeps its sign (%)") and has all its links present ("Survives (%)"). When k paths of the same sign tie exactly on that sign's top score in a version, they share the win and each gets 1/k of it. Shares are whole percentages; "<1" and ">99" mark values that are close to, but not exactly, 0 and 100. Below the table, at most five links are listed whose change (the link dropped out or flipped its sign) most raises the chance that the overall top route changes, each with its share (the versions in which both the link and the top route changed) and its lift (the difference in that chance with and without the link changed). When the path list is complete, only links of the top path can change the top route, so only those are listed; when it is incomplete, a link is listed only if its lift is larger than twice its standard error. The check always uses the pair last traced, not the current "From" and "To". Changing the model or tracing again discards the result, and a new click supersedes a run still in progress.

**CSV export.** "Download paths (CSV)" saves causal_paths.csv with one row per path in ranked order and the columns rank, path_ids, path_labels, polarity, length, score, bottleneck_source, bottleneck_target, bottleneck_strength, bottleneck_confidence, delay_immediate, delay_short, delay_long, min_confidence and truncated. Paths are written with " > " between elements, scores are unrounded, and a text cell that starts with a formula character (=, +, -, @, tab or carriage return) is prefixed with a single quote so a spreadsheet does not run it.

## 38. SES subsystem modules (hypermodules)

Pinheiro, Peralta and Lewinsohn (2026) formalise **hypermodules** in tripartite ecological networks: cohesive groups of species that co-cluster across two or more interlinked bipartite networks. A DAPSI(W)R(M) diagram is also multipartite, with ecological, social and governance tiers. SESPy builds the three bipartite tier-pair projections, runs community detection on each, links modules from different projections when they share hinge-tier elements, and reports each connected group of linked modules as one subsystem module whose members are the union of the linked modules' elements, together with a hypermodularity score (the share of typed elements that belong to one). The procedure is a reconstruction rather than a re-implementation: the published algorithm was not reachable in full, congruence works through hinge-tier elements because a cross-tier pair co-occurs in exactly one projection, and the threshold is size-aware because a flat threshold cannot fire on chain-shaped models. Every way a model can yield zero modules has its own explanation on screen.

## 39. Uncertainty scoring (D2D)

Uleman, Crielaard and Elsenburg et al. (2026) propose Diagrams-to-Dynamics: rather than trust one CLD, sample many plausible variants and ask which conclusions survive. SESPy's Monte Carlo option, offered on the Loop Analysis and Leverage Points panels, drops edges and flips signs at random for a chosen number of samples and recomputes. The probability that an edge is dropped, or kept but flipped, falls with its confidence: 0.5 times (5 minus confidence) over 4, so a confidence-5 edge is never perturbed and a confidence-1 edge is perturbed half the time. For each element it reports a 95% interval of the leverage score and an "unstable" flag when that interval straddles zero; for each loop it reports the probability that the loop exists at all and the probabilities of it being reinforcing or balancing, with a "contested" flag when neither dominates. Read a narrow interval as a robust conclusion and a contested loop as one whose behaviour depends on links the group is unsure about.

## 40. Loop dominance over time

Which feedback loop governs the behaviour at a given moment is the classic question of loop-dominance analysis (Ford, 1999; Schoenberg, Davidsen and Eberlein, 2020). Nguyen, Dinh and Tran (2026) and Imtihan, Edinov and Suhaemi (2026) both use shifts in loop dominance to explain transitions in qualitative CLDs. SESPy attributes activity in the linear simulation to loops: at each iteration, each loop's raw activity is the absolute product of its edge weights times the mean absolute state of its nodes, its share is that activity relative to all loops (self-loops are excluded), and the dominant loop is the one with the largest share. A dominance shift is reported when the leading loop changes and holds for several steps. The overlay is explicitly an attribution on one run from one initial state, not a proof that the loop causes the behaviour.

## 41. Signed propagation

Donlan, Arteaga-Bengoa and Carrasco (2026, preprint) evaluate interventions in small-scale fisheries by releasing tokens at an intervention node and letting them random-walk through the CLD. SESPy's earlier token diffusion did the same: each token took a uniformly random outgoing link, stopped only at a dead end, and every revisit counted again, so loops inflated the totals, and its intervals measured only the noise of the random draw. Signed propagation follows the development concept note *Causal Pathways and Dynamic Propagation for a Marine Intervention* (November 2026, unpublished). It asks three questions: how likely the influence of an intervention is to reach each element, how soon it gets there, and with what sign, with links weighted by strength and the influence fading along the way. Its uncertainty comes from doubt about the map itself, not from the random draw. Causal paths (section 37) explain why an effect is possible; propagation shows how broadly and how fast influence may spread under stated assumptions. It is a structural simulation, not a forecast, and its numbers are not effect sizes.

**The walk.** Every token starts at the chosen element with sign + and weight 1. At each step, every token still moving does the following, in order. It moves along one outgoing link, chosen with probability proportional to the link's weight: weak 0.30, medium 0.55, strong 0.80, the weights of section 37 ("By link strength"), or all links alike ("Equal"). A link with no or an unknown strength counts as medium, and the panel says how many did. It multiplies its sign by the link's sign, so a negative link flips it. It keeps the share "Decay per step" of its weight; the rest is counted as decayed. It deposits its remaining weight at the element it reached, as positive or negative mass by its sign; every arrival deposits, so a loop counts again, but each pass carries less weight. Then it stops with the probability "Stop chance per step", and a token that has not stopped at an element with no outgoing links is absorbed there. Tokens still moving after the last step are reported as such. When two connections join the same pair of elements the last one counts, and self-loops are skipped. The random stream is fixed (seed 0), so a run is reproducible; runs from different intervention points share it, which narrows but does not remove chance differences between them.

**Presets.** "Interactive (1,000 tokens)": 8 steps, decay 0.8, stop chance 0.15, links by strength. "Report (10,000 tokens)": the same with ten times as many tokens, for a steadier table. "Equal links, no decay (Donlan et al. 2026)": 1,000 tokens, 8 steps, decay 1, stop chance 0 and equal link choice, the walk of the earlier token diffusion, reported in the new columns. It is the same kind of walk, not a draw-for-draw reproduction of the earlier numbers.

**The table.** One row per element other than the source that at least one token reached, most-reached first. "Reach" is the share of tokens that visited the element at least once (0 to 1). "Median first step" is the median step of the first visit among those tokens (the lower middle value when the count is even). "+ share" and "− share" split the mass deposited at the element into its positive and negative parts; they read "—" when no mass arrived, as with decay 0. "Net mass" is positive minus negative mass per injected token. "Sign" applies a noise rule so that a balanced element is not labelled by chance: the tokens are split into 20 batches, and the sign is "+" or "-" only when the batch means of the signed mass differ from zero at the 95% level (Student's t), and "~" otherwise. The line above the table accounts for all the injected weight: the shares decayed, stopped, absorbed at dead ends and still moving after the last step add up to 100% (up to rounding).

**Uncertainty.** "Estimate uncertainty" runs 200 perturbed versions of the network (seed 0) in the background, with the same rule as the path robustness check (section 37): every link may drop out with probability 0.5 × (5 − confidence)/4, and a link that stays may flip its sign with the same probability, so a confidence-5 link is never perturbed. A link with no confidence counts as 3, and the panel says how many did. Each version repeats the walk with the same settings and the same random stream, so a version whose map did not change reproduces the run exactly. "Reached in % of variants" is the share of versions in which the element is reached at all. "Sign holds in %" is the share in which the element's own sign, by the same noise rule, equals the sign of the uncertainty run's own baseline (at most 1,000 tokens, see below); a version in which the element is "~", unreached or of the opposite sign counts as not held, so the column is conservative. It reads "—, balanced" when that baseline sign is "~" and the table's is too. High shares mark conclusions that survive doubt about the links; low shares mark conclusions that depend on links the group is unsure about. Elements reached only in some versions are not listed.

**The 1,000-token cap.** The uncertainty run uses at most 1,000 tokens per version, to keep it within its time budget. Under the Report preset it therefore compares the versions with its own 1,000-token run, not with the 10,000-token table, and a caption says so. A table row that the 1,000-token run did not reach reads "—, rarely reached". When the 1,000-token run's sign for a row differs from the table's, which can happen under the Report preset (for example the shorter run rules "~" where the table shows "+"), the share would describe a different sign, so the "Sign holds in %" cell reads "—".

**CSV export.** "Download propagation (CSV)" saves propagation.csv. Leading rows starting with "#" give the parameters: source, steps, tokens, decay, stop chance, link choice and seed, plus the uncertainty run's versions, base, flip mode, strength draw, tokens and seed once it has been computed. Then comes one row per table row with the unrounded columns id, label, reach_probability, first_arrival_min, first_arrival_q50, positive_mass, negative_mass, signed_mass_mean, positive_share, negative_share and net_sign. After an uncertainty run the CSV adds reached_share and sign_holds_share and the 5th, 50th and 95th percentiles over the versions of reach and signed mass (reach_q05 to signed_mass_q95, with unreached versions counted as 0) and uncertainty_net_sign, the sign of the uncertainty run's own baseline that sign_holds_share is measured against. Those ranges are in the CSV only: on small models a single uncertain link can cut an element off in many versions, so the 5th percentile is often 0 and the range would read "0 to something" everywhere. Text cells get the same formula guard as the paths CSV (section 37). The library keeps the earlier `token_diffusion` function unchanged for scripts.

## 42. Laplacian stability and Boolean attractors

Two views from dynamical systems, ported from the R toolbox. SESPy builds the **graph Laplacian** from the magnitudes of the weighted adjacency matrix, in the chosen direction; signs are dropped for this view but still drive the Boolean rules. Its spectrum is summarised as the spectral radius, the largest eigenvalue modulus, which bounds how fast perturbations can grow, and the algebraic connectivity, the real part of the second-smallest eigenvalue. For an undirected graph the latter is zero exactly when the graph is disconnected; for the directed Laplacian used here it is a heuristic of how well connected the diagram is. The stability class does not use either number: it is "connected" when the diagram, with link directions ignored, is in one piece, and "disconnected" otherwise. A **Boolean network** treats each element as on or off and updates it by the sign of its weighted inputs; the attractors are the fixed points or cycles that every one of the 2^N starting states ends in, and a basin is the set of states that end in one attractor. Only the feedback core, the elements on a loop or between loops, decides the attractors: elements upstream of every loop settle to a constant pattern and read-outs follow the core. SESPy searches all on/off states of the core exhaustively, which is exact for cores of up to 20 elements, and samples whole-network trajectories from random starts above that (section 17).

## 43. Multi-rater consensus and contested edges

QSEM elicitation (Hulme, Radley and Brown, 2025) has several participants rate each connection independently. SESPy stores one rating per rater per connection, aggregates them into a consensus polarity and strength, and flags a connection as **contested** when the raters disagree on its sign. Contested edges are drawn thick with a warning marker on the diagram, propagate a warning into any loop they belong to, and are listed in their own view on the Rate Connections panel. A blind mode hides other raters' answers while a participant rates.

## 44. Stakeholder power × interest

The Stakeholders panel follows the MarineSABRES participatory-information management approach. Each stakeholder carries a power level and an interest level (Low, Medium, High); plotting them yields the four familiar engagement classes (key players to manage closely, keep satisfied, keep informed, monitor), with Medium counted on the high side of the cross-hair. Engagement activities and communications are logged by hand on the panel's own tabs; the class is a guide to what to plan, not something the panel plans for you.

## 45. Bayesian options: rater posteriors and the path-set belief network

Both are opt-in and neither writes to the stored consensus.

**Rater posteriors.** Each rating of a connection is treated as a partial observation weighted by the rater's confidence (confidence 5 counts as one observation, confidence 1 as a fifth). The sign gets a Beta(1,1) prior updated by the weighted counts of "+" and "−" ratings; the panel shows the posterior probability of a positive sign with its 95% credible interval. The strength gets a Dirichlet(1,1,1) prior over weak, medium and strong; the panel shows the most probable strength and its posterior mean. A connection is contested under this view when raters disagree on the sign and the credible interval still straddles 0.5; a unanimous edge is never marked contested, however few its raters, and a lone dissenter among many is discounted. With the flat prior a unanimous edge never reaches certainty: three confidence-5 raters still leave a one-in-five chance the sign is wrong, and that residual shrinks as raters accumulate. On the Loop Analysis panel the Monte Carlo option can flip each edge with the posterior probability that its stored sign is wrong, instead of the confidence heuristic of section 39; an edge whose stored majority sign disagrees with the confidence-weighted posterior therefore flips more often than not, and edges nobody has rated keep the heuristic.

**Path-set belief network.** A belief network must be acyclic, and a causal loop diagram is not. SESPy therefore builds one per question: for a chosen source and target it takes the simple causal paths between them (section 37), unions them, and if the union still contains a cycle removes the weakest link on it, says so, and counts only the paths left intact. Inference is exact but the engine is loaded on first use, so the first run in a session can take up to a minute. Every element on the paths becomes a binary node (low, high). Its probability of being high given its parents follows a noisy-OR: each parent that is "active" (high through a positive link, or low through a negative one) independently pushes the child high with a link probability derived from strength and confidence (weak 0.30, medium 0.55, strong 0.80 at confidence 5, halved at confidence 1), and a leak of 0.05 stands for everything outside the paths. Inference is exact (variable elimination), so the answer is reproducible. A forward query fixes the source high and reads the change everywhere downstream; a diagnostic query fixes the target high and asks how likely that makes the source. Read the change against the baseline: the baseline is the marginal with nothing observed, so a small change on a strongly connected element is still a real signal. With "Link probabilities from rater posteriors" on, a link that has ratings takes its sign probability and its expected strength from the rater posteriors of the paragraph above, and the sign is marginalised inside the noisy-OR: a parent pushes its child with the link strength times the probability that the link points that way. A link whose raters split evenly therefore carries no information at all rather than half as much, and because every uncertain link also feeds its child a little regardless of the parent's state, baselines under this option are not comparable with the stored-value baselines. With few raters the expected strength is pulled toward the middle value (about 0.55), so a stored strong link becomes weaker and a stored weak one stronger, until ratings accumulate. Links nobody has rated keep the stored values, the summary says how many links were rated, and in the per-route table the polarity column is still the diagram's sign while the change is the inference's.

**Extra evidence.** Besides the preset (source high or target high) any other element on the paths can be fixed high or low. The evidence is merged into one query: an element outside the paths is ignored and listed as such, and an element picked as both high and low, or against the preset, is a conflict that blocks the run. The summary names the focus element (the target, or the source when the target is fixed); with both fixed there is no focus and no per-route table.

**Per-route effect.** For every causal path left intact, SESPy builds a belief network over that path alone, applies the part of the evidence that lies on it, and reports the focus element's baseline, posterior and change along that single route. These are solo values: the baseline is the route's own no-evidence marginal, and because a noisy-OR is sub-additive and routes share links, the solo changes do not add up to the joint change reported above. Routes are ordered by the size of their solo change; ties are broken by comparing the paths' element ids.

---

# Part IV — References

Bibliographic details were verified against the scite index on 2026-09-05. Preprints are marked; they have not been peer reviewed.

## 46. Foundations

- Abson, D. J., Fischer, J., Leventon, J., et al. (2017). Leverage points for sustainability transformation. *Ambio*, 46(1), 30–39. https://doi.org/10.1007/s13280-016-0800-y
- Elliott, M., Burdon, D., & Atkins, J. P. (2017). "And DPSIR begat DAPSI(W)R(M)!" A unifying framework for marine environmental management. *Marine Pollution Bulletin*, 118(1–2), 27–40. https://doi.org/10.1016/j.marpolbul.2017.03.049
- Ford, D. N. (1999). A behavioral approach to feedback loop dominance analysis. *System Dynamics Review*, 15(1), 3–36. DOI `10.1002/(SICI)1099-1727(199921)15:1<3::AID-SDR159>3.0.CO;2-P` ([link](https://doi.org/10.1002/%28SICI%291099-1727%28199921%2915:1%3C3::AID-SDR159%3E3.0.CO;2-P))
- Hulme, A., Radley, D., & Brown, A. D. (2025). The Qualitative Systems Exploration Model (QSEM): A new framework to support the structural analysis of causal loop diagrams within participatory system dynamics. *System Dynamics Review*, 42(1). https://doi.org/10.1002/sdr.70015
- Kosko, B. (1986). Fuzzy cognitive maps. *International Journal of Man-Machine Studies*, 24(1), 65–75. https://doi.org/10.1016/S0020-7373(86)80040-2
- Meadows, D. H. (1999). *Leverage Points: Places to Intervene in a System*. The Sustainability Institute, Hartland, VT. (Report; no DOI.)
- Schoenberg, W., Davidsen, P. I., & Eberlein, R. L. (2020). Understanding model behavior using the Loops that Matter method. *System Dynamics Review*, 36(2), 158–190. https://doi.org/10.1002/sdr.1658
- Sterman, J. D. (2000). *Business Dynamics: Systems Thinking and Modeling for a Complex World*. Irwin/McGraw-Hill, Boston. (Book; no DOI.)
- Vester, F. (2007). *The Art of Interconnected Thinking: Ideas and Tools for a New Approach to Tackling Complexity*. MCB Verlag, Munich. (Book; no DOI.)

## 47. Literature that shaped v1.0 to v1.7

Listed by the SESPy feature each paper informed, with the release that shipped it.

- **Social-ecological fit (v1.0.0).** Fang, T., Wang, L. M., Duan, X., et al. (2026). Assessing social–ecological fit of sustained watershed environmental governance: A network-based evaluation in Dianchi Lake Watershed, China. *Environmental Impact Assessment Review*, 121, 108522. https://doi.org/10.1016/j.eiar.2026.108522
- **Signed edge weights on import (v1.0.0).** Ratnayake, S. S., Hunter, D., Reid, M., et al. (2026). Mapping the social–ecological nexus to determine system properties that maintain sustainability and productivity in village tank cascade systems of Sri Lanka. *Sustainability*, 18(12), 6151. https://doi.org/10.3390/su18126151
- **Meadows realm column (v1.0.0).** García, R. M., Amoroso, M. M., Goya, J. F., et al. (2026). How land-use scenarios shape sustainability? An indicator-based analysis to identify leverage points. *Ecological Indicators*, 188, 115042. https://doi.org/10.1016/j.ecolind.2026.115042
- **Uncertainty scoring (v1.0.0, asynchronous in v1.2.0).** Uleman, J. F., Crielaard, L., Elsenburg, L. K., et al. (2026). Diagrams-to-Dynamics (D2D): Exploring causal loop diagram leverage points under uncertainty. *BMC Medicine*, 24(1). https://doi.org/10.1186/s12916-026-04971-0
- **Governance gap (v1.4.0, issue #13).** Fraga, F., Defeo, O., Borthagaray, A. I., et al. (2026). Social–ecological network analysis of governance gaps in a newly designated marine protected area of the Global South. *Marine Policy*, 191, 107169. https://doi.org/10.1016/j.marpol.2026.107169
- **Governance actor influence (v1.4.0, #14).** Senghor, K., & Schlüter, A. (2026). Unpacking power dynamics and actor interactions across fisheries and marine protected areas governance: a comparative study of Saint Louis and Sangomar, Senegal. *Maritime Studies*, 25(3). https://doi.org/10.1007/s40152-026-00501-z
- **Cascade vulnerability (v1.4.0, #15).** Liu, X. G., Li, Z., Zhao, Y., et al. (2026). Network cascading effects reveal thresholds and nonlinearity in ecological vulnerability. *Environmental Research Letters*, 21(14), 144004. https://doi.org/10.1088/1748-9326/ae83cb
- **Causal paths (v1.4.0, #16).** Benito, D., Aguilar, J., & Ramírez, J. M. (2026). A dynamic explainability method for fuzzy cognitive maps based on causal and temporal evolution analysis. *Applied Soft Computing*, 202, 115925. https://doi.org/10.1016/j.asoc.2026.115925
- **Token diffusion (v1.4.0, #17; sampling-error handling #19 to #21), and the equal-links preset of signed propagation (v1.21.0).** Donlan, C. J., Arteaga-Bengoa, R., & Carrasco, S. A. (2026). A systems thinking approach to improve participatory processes in small-scale fisheries management. *Research Square* preprint. https://doi.org/10.21203/rs.3.rs-10397797/v1
- **Loop dominance over time (v1.4.0, #22).** Nguyen, H. D., Dinh, M. N., & Tran, M. T. (2026). Scaling regenerative supply chains in agriculture: An integrated framework of digital MRV, transition finance and socioecological resilience. *Systems Research and Behavioral Science*. https://doi.org/10.1002/sres.70145 — and Imtihan, I., Edinov, S., & Suhaemi, Z. (2026). Analysis of 5R waste management on green economy using causal loop diagram model in West Sumatera. *Indonesian Journal of Urban and Environmental Technology*, 9(2), 697–711. https://doi.org/10.25105/urbanenvirotech.v9i2.22457
- **Leverage depth and adjusted loop centrality (v1.5.0, #23).** Geekiyanage, D., Fernando, T., & Teixeira Fernando, L. (2026). Revealing leverage points of anticipatory action for fisheries through a systems thinking lens in developing island states. *Climate Risk Management*, 53, 100843. https://doi.org/10.1016/j.crm.2026.100843 — Brons, A., Mathijs, E., & Kiel, T. (2026). Leveraging change: a soft systems approach to transforming the EU food system. *Sustainability Science*. https://doi.org/10.1007/s11625-026-01872-2 — Rozhkov, A., Zellner, M., & Murphy, J. T. (2025). Identifying leverage points for sustainable transitions in urban–rural systems: Application of graph theory to participatory causal loop diagramming. *Environmental Science & Policy*, 164, 103996. https://doi.org/10.1016/j.envsci.2025.103996
- **SES subsystem modules (v1.6.0, #24).** Pinheiro, R. B. P., Peralta, G., & Lewinsohn, T. M. (2026). The hypermodular structure of tripartite ecological networks. *Proceedings of the Royal Society B*, 293(2077). https://doi.org/10.1098/rspb.2026.1348
- **Governance concentration (v1.6.1, corrected v1.6.2, #26).** Heredia, F., Chalcobsky, A., & Fracchia, M. (2026). Synergies in coupled human–natural systems: Forty years of evidence for biodiversity recovery and nature-based economic growth. *Research Square* preprint. https://doi.org/10.21203/rs.3.rs-10195628/v1
- **KL-divergence early warning (v1.7.0, #25).** Kraehling, Z. A. (2026). Entropy-based indicators of critical transitions in heavy-tailed networks under progressive node removal. *Research Square* preprint, v3. https://doi.org/10.21203/rs.3.rs-9204974/v3

---

# Appendix

## A. File formats

**Project file (`.json`).** Written by Save Project and read by Load Project. Top-level `elements` (list of objects with `id`, `label`, `type` and optional fields) and `connections` (list with `source`, `target`, `polarity` + or −, `strength` weak/medium/strong, `confidence` 1 to 5, `delay` immediate/short/long). Validation rejects duplicate ids, unknown element types, connections to unknown ids, self-loops and any value outside those vocabularies. Since 1.16.0 (schema 9) `metadata.reference_data` records, per R data file the session read, its source (`vendored` or `shared`), hash, version and the R release of SESPy's shipped copy.

**Excel workbook (`.xlsx`, `.xls`).** Read by Import Data. A sheet named Elements with columns id, label, type and a sheet named Connections with columns source, target; optional polarity, strength, confidence, delay and a numeric weight, which is mapped to a signed strength.

**QSEM model (`.qsem`, or `.json` uploaded on the Import panel).** The node-and-link graph exported by the QSEM app; themes can be mapped to DAPSI(W)R(M) types on import.

**Exports.** Report as `.html`, `.pdf` or `.docx`; stakeholder register as `.xlsx`, `.png` or `.pdf`; Behaviour Over Time data as `.csv`.

## B. URL parameters

- `?view=<panel>` opens that panel; the value is one of the navigation ids (`pims`, `stakeholders`, `templates`, `wizard`, `entry`, `rate`, `cld`, `loops`, `metrics`, `leverage`, `quadrant`, `boolean`, `simulation`, `bot`, `intervention`, `simplify`, `import`, `recent`, `report`). The app keeps this parameter current as you navigate.
- `?lang=<code>` (or `?language=`) sets the interface language for the session: `en`, `es`, `fr`, `de`, `lt`, `pt`, `it`, `no`, `el`.

## C. Glossary

- **ALC** — adjusted loop centrality, the signed sum of loop strengths an element sits on.
- **Balancing loop** — a feedback loop with an odd number of negative links; it counteracts change.
- **CLD** — causal loop diagram.
- **Contested edge** — a connection whose raters disagree on its sign.
- **DAPSI(W)R(M)** — Drivers, Activities, Pressures, State, Impact (on Welfare), Responses (as Measures).
- **Hypermodule** — the union of community-detection modules from at least two tier-pair projections that are linked through shared elements.
- **KL divergence** — Kullback–Leibler divergence, here between successive degree distributions during node removal.
- **lccf** — largest connected component fraction, relative to the original element count.
- **Leverage score** — the sum of standardised betweenness, eigenvector and PageRank.
- **Realm** — the Meadows level (parameters, feedbacks, design, intent) an intervention at an element would act on.
- **Reinforcing loop** — a feedback loop with an even number of negative links; it amplifies change.
- **Token** — a unit of influence that walks through the diagram in signed propagation (section 41).

## D. Known limitations

- Simplify Network is a preview; it does not change the project.
- Behaviour Over Time series are session-only and not saved with the project.
- Recent Projects records the browser upload's temporary path, so entries can vanish; Save Project does not add entries.
- The exact Boolean attractor search is limited to a feedback core of 20 elements; above that it is sampled, and it may miss rare attractors. Networks above 200 elements get no Boolean search.
- PDF export requires WeasyPrint; HTML and Word do not.
- The report omits stakeholders, the factor quadrant, Boolean, simulation and Behaviour Over Time results, and reports loops as reinforcing or balancing only.
- The KL early-warning rule cannot fire before step 3 of the cascade, so on hub-shaped models the departure follows the threshold rather than preceding it.
- Loop-based columns (ALC, loop dominance) are hidden or caveated when the loop enumeration hit its cap.
- The hypermodule procedure is a reconstruction of the published method, not a re-implementation.
