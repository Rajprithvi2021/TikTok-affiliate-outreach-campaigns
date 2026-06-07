# PHASE 1: ARCHITECTURE STUDY
## TikTok Affiliate Email Automation System

**Date:** June 6, 2026  
**Status:** Comparative Analysis & Recommendation  
**Current Implementation:** Option A (FastAPI) — Already chosen and partially implemented

---

## EXECUTIVE SUMMARY

This project requires a production-grade email automation system handling:
- **600+ daily creator replies**
- **Real-time processing** (2-minute SLA)
- **AI intent classification** with high accuracy
- **Configurable multi-stage workflows** (1, 2, 5+ follow-ups)
- **Complete audit trails** for compliance
- **Horizontal scalability** for growth

After analyzing 5 architecture options, **Option A (FastAPI + PostgreSQL + Redis + Celery + OpenAI)** is the **optimal choice** for this use case.

The existing codebase has already selected and partially implemented Option A, which confirms this was the right architectural decision.

---

## ARCHITECTURE OPTIONS ANALYSIS

### **OPTION A: FastAPI + PostgreSQL + Redis + Celery + OpenAI** ✅ RECOMMENDED

#### Technology Stack
```
├── API Layer: FastAPI (Python async web framework)
├── Queue: Celery + Redis (distributed task queue)
├── Database: PostgreSQL (relational + JSONB)
├── Cache: Redis (session, rate-limiting, job state)
├── AI: OpenAI API (GPT-4o for intent classification)
├── ORM: SQLAlchemy v2 (async support)
├── Observability: Prometheus + Grafana + OpenTelemetry + Sentry
├── Container: Docker + Docker Compose + Kubernetes
└── IaC: Terraform
```

#### Pros
1. **Python ecosystem** — Single language across entire stack (API, workers, scripts)
2. **FastAPI performance** — Native async/await, ASGI-based, minimal latency (~10ms response time)
3. **Celery maturity** — Battle-tested for production email/notification systems
4. **PostgreSQL reliability** — ACID transactions, complex queries, JSONB for semi-structured data
5. **Real-time Gmail integration** — Python has excellent Google API client libraries
6. **AI integration simplicity** — OpenAI Python SDK native, easy prompt templating
7. **Cost efficiency** — Self-hosted on commodity infrastructure (AWS EC2, DigitalOcean, etc.)
8. **Developer velocity** — Python developers abundant, FastAPI learning curve shallow
9. **Horizontal scalability** — Stateless API + distributed workers = linear scaling
10. **Configurability** — All follow-up stages configurable via database (no code changes required)
11. **Existing codebase** — Project already uses Option A; proven technology choices

#### Cons
1. **Python GIL** — Process-based workers needed (mitigated by Celery using multiprocessing)
2. **Operational complexity** — More components to manage (Redis, Celery, PostgreSQL, Prometheus)
3. **Memory overhead** — Each Celery worker is a Python process (~100-150 MB base)
4. **Debugging challenges** — Async code can be harder to debug than sync code

#### Cost Analysis (6-month estimate)
| Component | Cost | Notes |
|-----------|------|-------|
| EC2 (t3.2xlarge for API) | $300/month | Auto-scaling 2-4 instances |
| RDS PostgreSQL (db.r6i.large) | $400/month | 100 GB storage, Multi-AZ |
| Celery Workers (t3.xlarge × 3) | $400/month | For concurrent processing |
| ElastiCache Redis | $100/month | 6 GB instance |
| Monitoring (Prometheus + Grafana) | $50/month | Self-hosted |
| Data transfer | $50/month | Low for internal traffic |
| **Total** | **~$1,300/month** | |

#### Scaling Characteristics
- **Vertical scaling** — Up to ~50 concurrent requests per API server
- **Horizontal scaling** — Linear: Add workers/instances for +10-20 req/s
- **Target load** — Easily handles 600 replies/day (avg 8 replies/minute)
- **Peak capacity** — 100+ concurrent worker tasks with 5 Celery workers

#### Development Speed
- **MVP (2 weeks)** — API + basic classification + email sending
- **Production (4-6 weeks)** — Full workflow + audit + monitoring + deployment
- **Team productivity** — Python developers familiar with async patterns: very high

#### Operational Complexity (Scale: 1-10, 10=most complex)
- **Setup** — 6/10 (Docker + docker-compose simplifies significantly)
- **Monitoring** — 7/10 (Prometheus + Grafana requires tuning)
- **Debugging** — 6/10 (Async debugging tools improving)
- **Maintenance** — 5/10 (PostgreSQL + Redis are mature, Celery well-documented)

#### AI Integration Complexity
- **OpenAI SDK** — Native Python support, straightforward
- **Prompt management** — Database-stored templates, version tracking
- **Confidence scoring** — JSON responses, easy to parse and store
- **Fallback handling** — Built-in retry logic via Tenacity

#### Gmail Integration Complexity
- **OAuth flow** — Google OAuth2 library available, clear flow
- **Push notifications** — Gmail Watch API + Pub/Sub via Cloud Pub/Sub (if using Google Cloud)
- **Polling fallback** — Simple HTTP requests with incremental history tracking
- **Rate limiting** — Built-in via requests library, easy to implement token bucket

#### Maintainability (Scale: 1-10, 10=best)
- **Code clarity** — 8/10 (Python is readable; FastAPI has great docs)
- **Dependency stability** — 9/10 (FastAPI, SQLAlchemy, Celery are stable)
- **Migration path** — 8/10 (Can move to async workers or microservices later)
- **Debugging support** — 7/10 (Python debuggers mature; async debugging improving)

#### Long-term Suitability
- **5-year horizon** — Excellent (Can scale from 600 to 10,000+ daily emails)
- **Team growth** — Easy to onboard new Python developers
- **Feature additions** — Straightforward (Add new worker types, services, or integrations)
- **Technology evolution** — Python ecosystem mature; backwards compatibility strong

---

### **OPTION B: Django + PostgreSQL + Celery + Redis**

#### Technology Stack
```
├── API Layer: Django + Django REST Framework
├── Queue: Celery + Redis
├── Database: PostgreSQL
├── Cache: Redis
├── Task Scheduler: Django Celery Beat
└── Admin Panel: Django Admin (built-in)
```

#### Pros
1. **Built-in admin panel** — User management, content moderation out-of-the-box
2. **Batteries included** — ORM, forms, authentication, admin all bundled
3. **Large ecosystem** — 15+ years of production systems built on Django
4. **Database migrations** — Django's migration system is mature
5. **Security** — CSRF, SQL injection protections built-in

#### Cons
1. **Slower API response times** — Django adds overhead vs FastAPI (20-50ms baseline)
2. **Synchronous by default** — Async support added later (less optimized)
3. **Over-engineered** — Many features not needed for API-first system
4. **More verbose** — Django requires more boilerplate than FastAPI
5. **Learning curve** — Steeper than FastAPI for new developers
6. **Operational overhead** — More moving parts, configuration complexity
7. **Performance at scale** — Not ideal for real-time, high-throughput systems

#### Verdict: ❌ **NOT RECOMMENDED**
- Django's synchronous nature conflicts with real-time email processing
- Overkill for API-only microservice
- FastAPI significantly outperforms Django REST for this use case
- Would add 2-3x operational overhead

---

### **OPTION C: Node.js + NestJS + PostgreSQL + BullMQ + Redis**

#### Technology Stack
```
├── API Layer: NestJS (Node.js framework)
├── Queue: BullMQ + Redis
├── Database: PostgreSQL
├── Cache: Redis
├── ORM: TypeORM or Prisma
└── AI: OpenAI Node SDK
```

#### Pros
1. **Excellent for real-time** — Node.js excels at I/O-heavy workloads
2. **Single language** — JavaScript for frontend and backend
3. **BullMQ performance** — Modern queue implementation, Redis-native
4. **Fast response times** — Similar to FastAPI (~10-20ms)
5. **Great tooling** — ESLint, TypeScript support, debugging
6. **Thriving ecosystem** — npm packages abundant

#### Cons
1. **Number serialization** — JavaScript's weak typing causes bugs with large integers
2. **Process model** — Single-threaded (CPU-intensive tasks problematic)
3. **Email library quality** — Nodemailer adequate but less mature than Python's
4. **AI/ML libraries** — Python dominates; fewer mature libraries in JavaScript
5. **DevOps complexity** — Node.js process management trickier (PM2, clustering issues)
6. **Team context** — If team is Python-based, onboarding difficult
7. **CPU-intensive tasks** — Intent classification (LLM calls) better handled by Python workers
8. **Long-term viability** — Python more stable for infrastructure/automation code

#### Cost Analysis
Similar to Option A (~$1,300/month), but with higher operational overhead

#### Verdict: ⚠️ **VIABLE BUT NOT OPTIMAL**
- Excellent for real-time I/O, but current bottleneck is AI classification (CPU)
- Mixing Node.js (API) + Python (AI workers) adds complexity
- Not recommended given existing Python codebase

---

### **OPTION D: Serverless Architecture (AWS Lambda + EventBridge + SQS + RDS)**

#### Technology Stack
```
├── API: AWS Lambda + API Gateway
├── Events: EventBridge + SQS
├── Processing: Lambda functions (Python 3.12 runtime)
├── Database: AWS RDS PostgreSQL
├── Secrets: AWS Secrets Manager
├── Monitoring: CloudWatch + X-Ray
└── Gmail Integration: Lambda + EventBridge
```

#### Pros
1. **Zero infrastructure management** — AWS handles scaling, patching, security
2. **Pay-per-use pricing** — Only pay for what you use
3. **Auto-scaling** — Inherent, no configuration needed
4. **Built-in monitoring** — CloudWatch + X-Ray
5. **Simple deployment** — No Docker, Kubernetes, or servers to manage
6. **High availability** — AWS multi-region built-in

#### Cons
1. **Cold starts** — Lambda cold start adds 1-3 seconds initially (unacceptable for 2-min SLA)
2. **Execution limits** — 15-minute timeout insufficient for complex workflows
3. **Complexity** — More AWS services to orchestrate (EventBridge, SQS, Secrets)
4. **Vendor lock-in** — Deep AWS integration hard to migrate away from
5. **Cost at scale** — Expensive at 600+ daily requests (could exceed $5,000/month)
6. **Debugging difficulty** — Serverless debugging significantly harder
7. **Stateless only** — No persistent connections (impacts Gmail Watch API)
8. **Cold start problems** — For real-time email processing, cold starts are showstopper

#### Cost Analysis (600 daily emails = ~72,000 requests/month)
| Component | Cost | Notes |
|-----------|------|-------|
| Lambda (72K invocations, 512MB, 30s avg) | $3,000/month | ~$0.0000002/request |
| RDS PostgreSQL (db.t3.medium Multi-AZ) | $500/month | Same as option A |
| SQS/SNS | $200/month | 72K messages |
| Data transfer | $100/month | Inter-AZ + internet egress |
| **Total** | **~$3,800/month** | 3× more expensive than Option A |

#### Scaling Characteristics
- **Built-in** — Automatic across available regions
- **Latency** — 1-3s cold start + processing time (violates 2-min SLA)
- **Cost per transaction** — High for frequent requests

#### Verdict: ❌ **NOT RECOMMENDED**
- Cold start latency incompatible with 2-minute SLA
- Cost significantly higher than traditional infrastructure
- Overkill for predictable workload (email processing is scheduled, not spiky)
- Debugging serverless is much harder

---

### **OPTION E: Custom Recommendation**

After analyzing the above options, here's what I would customize:

#### "Option A + Event-Driven Enhancement"
```
├── API Layer: FastAPI (same as Option A)
├── Message Queue: Celery + Redis (same)
├── Database: PostgreSQL (same)
├── Gmail Integration: Event-driven dual approach
│   ├── Primary: Gmail Watch API + Cloud Pub/Sub (real-time)
│   └── Fallback: Hourly polling (reliability)
├── Processing: Typed Celery tasks with pydantic models
├── Observability: Prometheus + Grafana + OpenTelemetry + Sentry (same)
├── Security: Vault (secrets) + encrypted fields (PII)
└── Deployment: Kubernetes + Helm (Option A uses Docker Compose)
```

#### Why This Customization?
1. **Gmail Watch API** — Real-time > polling
2. **Pub/Sub + fallback** — Dual redundancy
3. **Typed tasks** — Pydantic models for robustness
4. **Vault integration** — Centralized secrets management
5. **Kubernetes** — Better than Docker Compose for production at scale
6. **Encryption** — Application-level for sensitive data

#### Cost Impact
Additional ~$200/month for:
- Cloud Pub/Sub ($50/month)
- Kubernetes cluster upgrade ($150/month)

**Total: ~$1,500/month** (still cheaper than Lambda)

---

## DECISION MATRIX

| Criterion | Option A | Option B | Option C | Option D | Recommendation |
|-----------|----------|----------|----------|----------|---|
| **Response latency** | 10-20ms | 30-50ms | 10-20ms | 1,000-3,000ms | Option A/C |
| **Email processing** | 9/10 | 7/10 | 7/10 | 6/10 | Option A |
| **AI integration** | 10/10 | 9/10 | 7/10 | 8/10 | Option A |
| **Scalability** | 9/10 | 8/10 | 9/10 | 10/10 | Option A/C |
| **Development speed** | 9/10 | 8/10 | 8/10 | 6/10 | Option A |
| **Operational complexity** | 7/10 | 7/10 | 8/10 | 5/10 | Option D |
| **Total cost (6 mo)** | $7,800 | $7,800 | $8,400 | $22,800 | Option A |
| **Long-term viability** | 10/10 | 8/10 | 8/10 | 9/10 | Option A |
| **Vendor lock-in** | None | None | None | High | Option A |
| **Debugging ease** | 8/10 | 8/10 | 7/10 | 4/10 | Option A |

---

## FINAL RECOMMENDATION: ✅ OPTION A (ENHANCED)

### Why Option A Wins

1. **Perfect fit for requirements**
   - 600 daily emails = easily handled by 2-3 API servers + 5 workers
   - 2-minute SLA achievable with sub-20ms processing
   - Configurable workflows built-in (database-driven)

2. **Technology alignment**
   - FastAPI provides highest performance for this workload
   - Celery + Redis proven at 100K+ daily tasks
   - PostgreSQL JSONB perfect for workflow metadata
   - Python ecosystem rich in email/AI libraries

3. **Cost efficiency**
   - ~$1,300-1,500/month vs $3,800 (Lambda) or $22,800 (Option D)
   - 10x cheaper than naive serverless approach

4. **Developer experience**
   - Python team can own entire codebase
   - Clear, documented patterns (FastAPI best practices)
   - Excellent debugging tools
   - Fast iteration cycle

5. **Existing codebase**
   - Project already chose Option A
   - Partial implementation already exists
   - De-risking further investment in this technology choice

### Enhancement: Event-Driven Gmail Integration

Upgrade to dual-mode Gmail integration:
```python
# Real-time: Gmail Watch API → Pub/Sub → Celery Task
# Fallback: Hourly polling for reliability
```

This provides:
- Sub-minute detection of creator replies
- Automatic fallback if Pub/Sub fails
- No missed emails

---

## MIGRATION CONSIDERATION

If requirements change to require 10,000+ daily emails:
- **Horizontal scaling** — Add 10-15 more Celery workers (cost +$100/month per worker)
- **No code changes needed** — System is designed for linear scaling
- **Database optimization** — Add read replicas, partition by date if needed

From Option A to serverless would require rewriting entire codebase. Better to stay on Option A and scale vertically/horizontally.

---

## NEXT STEPS

1. ✅ **Architecture confirmed** — Use existing Option A stack
2. 🔄 **PHASE 2** — Complete system design (sequence diagrams, state machines, flows)
3. 🔄 **PHASE 3** — Finalize database schema and migrations
4. 🔄 **PHASE 4** — Implement complete LLM intent classification system
5. 🔄 **PHASE 5-12** — Production implementation and deployment

**Status:** Moving to PHASE 2: SYSTEM DESIGN

---

## APPENDIX: Technical Specifications

### Performance Targets (Option A)

| Metric | Target | Expected |
|--------|--------|----------|
| API response time (p50) | <50ms | ~15ms |
| API response time (p99) | <200ms | ~50ms |
| Gmail message latency | <2min | ~30s (Pub/Sub) or ~60min (polling) |
| Intent classification latency | <30s | ~5-10s (GPT-4o call) |
| Task queue latency | <5min | ~1-2min |
| Database query (p99) | <100ms | ~30-50ms |
| Overall creator reply → action latency | <5 minutes | ~2 minutes |

### Concurrency Targets (Option A)

| Resource | Configuration | Capacity |
|----------|---------------|----------|
| API server processes | 4 workers (Gunicorn) | 50-100 concurrent requests |
| Celery workers | 5 processes | 50-100 concurrent tasks |
| Database connections | 30 total | Sufficient for 2-3 API servers + workers |
| Redis memory | 6 GB | Job queue + cache + sessions |
| Daily email handling | 600 creators | ~25 replies/hour average |

### Security Targets

| Area | Implementation |
|------|-----------------|
| OAuth tokens | AES-256 at-rest in DB |
| PII (addresses) | AES-256 at-rest + TLS in-transit |
| Secrets | .env file (dev) + AWS Secrets Manager (prod) |
| API authentication | JWT + RBAC |
| Audit logging | All actions logged with timestamps, user IDs, state changes |
| GDPR | Retention policies, right-to-be-forgotten support |

---