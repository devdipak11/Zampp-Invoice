# Process map

Matchbook AP turns a vendor invoice PDF into one of four decisions. Nine stages run in order; each one is
recorded (status, timing, output, rules) and streamed live to the run view.

> **The LLM reads, rules decide, the LLM explains.** The model is used in stage 3 (reading the document) and
> stage 9 (writing the explanation). Every approve / hold / reject outcome comes from deterministic, versioned,
> unit-tested rules in stages 4–8.

## Pipeline

```mermaid
flowchart TD
    A([Invoice PDF arrives<br/>upload · demo · API · email]) --> S1
    S1[1 · Receive<br/>PDF check, size, SHA-256, pages] --> S2
    S2[2 · Read document<br/>text layer or scan, thumbnails] --> S3
    S3[3 · Extract<br/>LLM reads fields with confidence + evidence<br/>cache first for known files] --> S4
    S4[4 · Validate<br/>required fields, line maths, totals, GST] --> S5
    S5[5 · Vendor check<br/>GSTIN → name → alias, status, bank account] --> S6
    S6[6 · Duplicate check<br/>file hash, vendor + number, fuzzy signals] --> S7
    S7[7 · PO & receipt match<br/>explicit or inferred PO, prices, quantities vs GRN,<br/>cumulative billing] --> S8
    S8{8 · Decide<br/>pure function of rule results} --> S9
    S9[9 · Explain & act<br/>summary, vendor email, ERP payload]
    S9 --> D1([AUTO_APPROVED<br/>ERP payload + PO consumed])
    S9 --> D2([NEEDS_REVIEW<br/>review question + suggested action])
    S9 --> D3([NEEDS_INFO<br/>email to on-file vendor contact])
    S9 --> D4([REJECTED<br/>reason + notice draft])

    classDef llm fill:#eef2f7,stroke:#4a5b70,color:#1c2733;
    classDef rules fill:#ffffff,stroke:#8a8f98,color:#1c2733;
    class S3,S9 llm;
    class S4,S5,S6,S7,S8 rules;
```

A stage that fails never crashes the run. Later stages are skipped and the run ends in
`NEEDS_REVIEW` with reason `SYSTEM_ERROR` (rule `R-SYS-01`), with the error shown in the run view.

## Decision precedence

First match wins; every reason that fired is still listed on the run.

```mermaid
flowchart TD
    R([All rule results]) --> Q1{Confirmed duplicate?<br/>Blocked vendor?<br/>Not a tax invoice?}
    Q1 -- yes --> REJ([REJECTED])
    Q1 -- no --> Q2{Bank details changed?<br/>GSTIN differs from master?<br/>Unknown vendor?}
    Q2 -- yes --> CRIT([NEEDS_REVIEW · critical])
    Q2 -- no --> Q3{A critical field is<br/>absent from the invoice?}
    Q3 -- yes --> INFO([NEEDS_INFO])
    Q3 -- no --> Q4{Low confidence · maths or GST failure ·<br/>no PO · inferred PO · price or qty outside tolerance ·<br/>over-billing · possible duplicate · above ceiling ·<br/>system error}
    Q4 -- yes --> REV([NEEDS_REVIEW])
    Q4 -- no --> OK([AUTO_APPROVED<br/>warnings shown as notes])
```

| Tier | Decision | Rules that lead here |
|---|---|---|
| 1 | `REJECTED` | R-DUP-01 file already processed · R-DUP-02 fuzzy duplicate (all signals agree) · R-DUP-03 same vendor + invoice number · R-VEN-02 vendor blocked · R-DOC-01 not a tax invoice |
| 2 | `NEEDS_REVIEW` (critical) | R-VEN-03 bank account differs · R-GST-04 GSTIN differs from master · R-VEN-01 vendor not found |
| 3 | `NEEDS_INFO` | R-EXT-01 critical field absent |
| 4 | `NEEDS_REVIEW` | any other failing rule, plus the warnings that need a human: R-EXT-02, R-PO-05, R-DUP-04, R-APR-01, R-SYS-01 |
| 5 | `AUTO_APPROVED` | nothing above fired; remaining warnings appear as notes |
