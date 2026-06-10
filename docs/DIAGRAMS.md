# Architecture & Flow Diagrams

All diagrams render automatically on GitHub. Sources live in `docs/diagrams/*.mermaid` and are validated by a Mermaid parser. Complete current set (9).

| # | Diagram | What it shows |
|---|---------|---------------|
| 1 | Single-label request flow | End-to-end path: Zero Trust layers, extractor choice, barcode decode, record + ledger |
| 2 | Verification decision logic | How each field (incl. barcode/UPC) is judged and the overall verdict derived |
| 3 | Batch processing flow | Bounded-concurrency fan-out with per-file isolation |
| 4 | Zero Trust deployment topology | Gateway, replicas, Redis, in-boundary model, records DB, ledger |
| 5 | End-user flow | The compliance agent's journey (single + batch) |
| 6 | AI analytics pipeline | Metadata-only outcomes → metrics → AI leadership briefing |
| 7 | Agentic architecture | How the workflow could grow into a multi-agent system |
| 8 | Determination-record data model | Opt-in persistence, the DB, retention, governance gates |
| 9 | Ledger anchoring & verification | Tamper-evident hash anchoring + the proof-of-integrity flow |

## 1. Single-label request flow (through the Zero Trust layers)

```mermaid
%% Single-label request: end-to-end data flow through the Zero Trust layers,
%% including the optional in-boundary model, barcode cross-check, and record/ledger.
flowchart TD
    A([Agent uploads label image + application fields incl. optional UPC]) --> B[Browser SPA<br/>static/app.js]
    B -->|POST /api/verify multipart| C{{Agency API Gateway<br/>TLS · WAF · SSO/mTLS}}
    C --> D[SecurityHeaders middleware<br/>CSP · HSTS]
    D --> E[RateLimit middleware<br/>SC-5 · memory or Redis]
    E --> F[Audit middleware<br/>request-id + principal]
    F --> G{require_token<br/>AC-3 / IA-2 defense-in-depth}
    G -->|missing/invalid| G1([401 / 403])
    G -->|ok or auth disabled| H[verify_label handler]
    H --> I[_validate_upload<br/>type · size SI-10]
    I -->|invalid| I1([400])
    I --> J[get_extractor]
    J --> K{EXTRACTOR}
    K -->|claude| L[Claude vision API<br/>downscale ≤1568px]
    K -->|bedrock| LB[Claude via AWS Bedrock<br/>in-boundary · no public egress]
    K -->|mock| M[Mock extractor<br/>offline ground truth]
    L --> N[ExtractedLabel]
    LB --> N
    M --> N
    N --> BC{UPC provided<br/>and not already read?}
    BC -->|yes| DEC[decode_barcode<br/>zxing-cpp 1-D decoder]
    BC -->|no| O
    DEC --> O[verify - pure engine]
    O --> AN[record metadata<br/>analytics · AU-3 safe]
    AN --> RC{RECORDS_BACKEND}
    RC -->|none default| LGR
    RC -->|sqlite / postgres| DB[(persist determination<br/>retention-bounded)]
    DB --> LGR{LEDGER_BACKEND}
    LGR -->|local / QLDB / Fabric| ANCH[anchor SHA-256<br/>tamper-evident]
    LGR -->|none| P
    ANCH --> P([JSON response → result cards · record export])
    L -.timeout/api error.-> R([422 user-safe message])
    LB -.timeout/api error.-> R
```

## 2. Verification decision logic (how each field is judged)

```mermaid
%% How the verification engine decides each field and the overall verdict.
flowchart TD
    S([verify application, extracted]) --> BN[Brand name<br/>compare_text_field]
    S --> CT[Class/type<br/>compare_text_field · optional]
    S --> AB[Alcohol content<br/>compare_alcohol_content]
    S --> NC[Net contents<br/>compare_net_contents]
    S --> UPCQ{Application UPC provided?}
    UPCQ -->|yes| BCK[Barcode<br/>compare_barcode]
    UPCQ -->|no| SKIP[barcode NOT_CHECKED<br/>not surfaced]
    S --> GW[Government warning<br/>check_government_warning]

    subgraph TEXT[compare_text_field logic]
        T1{Exact match?} -->|yes| TM[MATCH]
        T1 -->|no| T2{Same ignoring<br/>case/punctuation?}
        T2 -->|yes| TMc[MATCH + note<br/>STONE'S THROW = Stone's Throw]
        T2 -->|no| T3{Similarity ≥ 85%?}
        T3 -->|yes| TR[NEEDS_REVIEW]
        T3 -->|no| TX[MISMATCH]
    end
    BN --> TEXT

    subgraph BAR[compare_barcode logic]
        B1{App UPC parses?} -->|no| BRV[NEEDS_REVIEW]
        B1 -->|yes| B2{Label barcode read?}
        B2 -->|no| BMI[MISSING]
        B2 -->|yes| B3{UPC equivalent<br/>UPC-A / EAN-13?}
        B3 -->|yes| BMA[MATCH<br/>+ note if check digit invalid]
        B3 -->|no| BMX[MISMATCH]
    end
    BCK --> BAR

    subgraph WARN[Government warning - strict 27 CFR 16.21]
        W1{Present?} -->|no| WM[MISSING]
        W1 -->|yes| W2{Prefix in ALL CAPS?}
        W2 -->|no| WX1[MISMATCH<br/>caps issue]
        W2 -->|yes| W3{Body word-for-word?}
        W3 -->|no| WX2[MISMATCH<br/>point to first wrong word]
        W3 -->|yes| WMa[MATCH]
    end
    GW --> WARN

    BN --> AGG[Aggregate]
    CT --> AGG
    AB --> AGG
    NC --> AGG
    BCK --> AGG
    GW --> AGG
    AGG --> O1{Any MISMATCH<br/>or warning MISSING?}
    O1 -->|yes| FAIL([overall = FAIL])
    O1 -->|no| O2{Any MISSING /<br/>NEEDS_REVIEW /<br/>illegible?}
    O2 -->|yes| REV([overall = NEEDS_REVIEW])
    O2 -->|no| PASS([overall = PASS · NOT_CHECKED ignored])
```

## 3. Batch processing flow (bounded concurrency, per-file isolation)

```mermaid
%% Batch path: bounded-concurrency fan-out with per-file isolation.
flowchart TD
    A(["POST /api/verify-batch<br/>images plus applications JSON"]) --> B{count ≤ MAX_BATCH_SIZE?}
    B -->|no| B1([400])
    B -->|yes| C{applications valid JSON object?}
    C -->|no| C1([400])
    C -->|yes| D["asyncio.gather over files<br/>Semaphore = BATCH_CONCURRENCY"]
    D --> E[per file: process]
    E --> F{app data present?}
    F -->|no| FE["item ok=false<br/>error, isolated"]
    F -->|yes| G["read plus verify under semaphore<br/>memory bounded"]
    G -->|ExtractionError| GE["item ok=false<br/>error, isolated"]
    G -->|success| GS["item ok=true<br/>VerificationResult"]
    FE --> H[collect results]
    GE --> H
    GS --> H
    H --> I(["JSON array → summary pills plus table"])
```

## 4. Production Zero Trust deployment topology

```mermaid
%% Production Zero Trust deployment topology (OMB M-22-09): shared rate-limit
%% store, in-boundary model, opt-in records DB, and tamper-evident ledger.
flowchart LR
    U([Compliance agent<br/>managed device]) -->|HTTPS| GW[Agency API Gateway / Ingress<br/>TLS · WAF · SSO+MFA · mTLS]
    GW -->|authenticated + principal header| NS

    subgraph NS[Kubernetes namespace - default-deny NetworkPolicy]
        SVC[Service ClusterIP :80] --> POD1[verifier pod 1<br/>non-root · read-only FS<br/>caps dropped · seccomp]
        SVC --> POD2[verifier pod 2<br/>non-root · read-only FS<br/>caps dropped · seccomp]
        POD1 -.shared limits.-> REDIS[(Redis<br/>rate-limit store SC-5)]
        POD2 -.shared limits.-> REDIS
    end

    POD1 -->|egress :443 in-VPC only| MODEL[(FedRAMP-authorized model<br/>Bedrock GovCloud · PrivateLink)]
    POD2 --> MODEL
    POD1 -->|TLS · private subnet| DB[(Approved managed DB<br/>RDS/Aurora Postgres<br/>KMS-FIPS · opt-in)]
    POD2 --> DB
    POD1 -->|hash only| LED[(Verifiable ledger<br/>QLDB / Fabric<br/>tamper-evident · no PII)]
    POD2 --> LED
    POD1 -.stdout JSON audit.-> LOG[(Agency log pipeline<br/>AU-2/AU-3 · monitoring)]
    SEC[(Secret store<br/>KMS / Key Vault)] -.injected at deploy.-> NS
```

## 5. End-user flow (compliance agent journey)

```mermaid
%% End-user (compliance agent) journey, single-label and batch.
flowchart TD
    START([Agent opens tool]) --> TAB{Which task?}
    TAB -->|one label| S1[Drop label image<br/>thumbnail confirms]
    S1 --> S2[Type application fields<br/>brand required]
    S2 --> S3[Click Check This Label]
    S3 --> S4[Spinner · result in seconds]
    S4 --> S5[Verdict banner<br/>Pass / Fail / Needs Review]
    S5 --> S6[Per-field cards<br/>app vs label compare]
    S6 --> ACT{Agent decision}
    ACT -->|all good| AP[Approve]
    ACT -->|specific issue| RJ[Send filer precise correction]

    TAB -->|many labels| B1[Select many images]
    B1 --> B2[Fill per-file table<br/>or paste spreadsheet]
    B2 --> B3[Click Check All]
    B3 --> B4[Summary strip<br/>passed / failed / review]
    B4 --> B5[Triage the reds only]
    B5 --> ACT
```

## 6. AI-powered analytics pipeline (metadata only)

```mermaid
%% AI-powered analytics: outcomes become compliance intelligence (metadata only).
flowchart LR
    V[verify - each label] -->|metadata only| REC[analytics.store.record<br/>verdict · field verdicts<br/>class · time · ts]
    REC --> MEM[(Bounded in-memory<br/>window)]
    REC -.structured metric line.-> LAKE[(Agency log / BI pipeline<br/>data lake · dashboard)]

    MEM --> SUM["/api/analytics/summary<br/>throughput · per-field problem rate<br/>latency · time saved"]
    SUM --> AI{{"/api/analytics/insight<br/>Claude writes the briefing"}}
    AI --> DIR([Director-ready<br/>plain-language memo])
    SUM --> DASH([Dashboard / BI view])

    LAKE -.roadmap.-> PRED[Anomaly detection ·<br/>filer rework reports ·<br/>workload forecast]
    PRED -.feedback.-> RULES[Suggested new<br/>verification rules]
    RULES -.-> V

    NOTE[No PII: never brand text,<br/>values, or images] -.guards.-> REC
```

## 7. Agentic architecture (how we could build agents to help)

```mermaid
%% How an agentic version of the workflow could be built. Each agent is a
%% bounded, single-responsibility AI worker coordinated by an orchestrator,
%% with a human compliance agent kept in the loop on every consequential call.
flowchart TB
    subgraph INTAKE[Intake]
      Q([Application + label image<br/>single or 300-label batch])
    end
    Q --> ORCH{{Orchestrator agent<br/>routes · retries · enforces SLA}}

    subgraph WORKERS[Specialist agents - bounded tools]
      IQ[Image-Quality agent<br/>glare/angle/blur → de-skew<br/>or request better photo]
      EX[Extraction agent<br/>vision → structured fields]
      VR[Verification agent<br/>rules engine + judgment<br/>per-field verdicts]
      RG[Regulation agent<br/>retrieves current 27 CFR rules<br/>RAG over TTB guidance]
      CORR[Correction-drafting agent<br/>writes precise filer notice]
    end

    ORCH --> IQ
    IQ -->|legible| EX
    IQ -->|too poor| HUMAN
    EX --> VR
    RG -.grounds.-> VR
    VR -->|pass| ORCH
    VR -->|fail| CORR
    VR -->|ambiguous| HUMAN([Human compliance agent<br/>final determination])
    CORR --> HUMAN

    ORCH --> INS[Insights agent<br/>aggregates outcomes →<br/>leadership briefing]
    HUMAN -->|decision logged| AUD[(Audit + metrics<br/>metadata only)]
    AUD --> INS

    GUARD[Guardrails: auth · rate limit · no PII ·<br/>human-in-the-loop · full audit trail]
    GUARD -.governs.-> ORCH
```

## 8. Determination-record data model (opt-in persistence)

```mermaid
%% Opt-in determination-record persistence: data flow + retention (off by default).
flowchart LR
    V[verify result] --> GATE{RECORDS_BACKEND}
    GATE -->|none default| DROP([nothing persisted<br/>system stays PII-free])
    GATE -->|sqlite / postgres| SAVE[RecordStore.save]
    SAVE --> DB[(Approved managed DB<br/>encrypted at rest KMS/FIPS<br/>private subnet · TLS)]
    SAVE --> PURGE[retention purge<br/>delete older than N days]
    DB --> API["/api/records/id<br/>auth-gated AC-3"]
    API --> AGENT([Agent / auditor<br/>reproduce a determination])
    GOV[PIA / SORN / NARA schedule<br/>completed before go-live] -.governs.-> GATE
```

## 9. Ledger anchoring & verification (tamper-evident provenance)

```mermaid
%% Tamper-evident anchoring + verification (hashes only, never PII). Opt-in.
flowchart TD
    V[verify result] --> PB[canonical determination payload<br/>verdicts · CFR refs · timing]
    PB --> H[SHA-256 hash]
    PB --> RDB[(Off-chain record DB<br/>deletable · retention-bounded)]
    H --> LG{LEDGER_BACKEND}
    LG -->|none default| OFF([no anchor])
    LG -->|local / QLDB / Fabric| AN[append entry<br/>links to prev entry hash]
    AN --> CHAIN[(Append-only ledger<br/>hash + metadata only<br/>NO PII)]

    subgraph VERIFY[Later: prove a determination is unaltered]
      R2[re-fetch off-chain record] --> H2[re-hash]
      H2 --> CMP{hash == anchored hash<br/>AND chain intact?}
      CHAIN -.anchored hash.-> CMP
      CMP -->|yes| OK([verified ✓<br/>unaltered since decision])
      CMP -->|no| BAD([tamper detected ✗])
    end
    RDB -.-> R2
```
