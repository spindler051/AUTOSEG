# Ecosystem scope — Workaholic, Officina and AUTOSEG

**Status:** scope document. It describes what each layer is for and how the
pieces relate. It is not a roadmap, an implementation authorization or a
commitment to build every surface now.

## 1. One-sentence scope

Independent service businesses should be able to run their work, own their
data and publish their own public presence — on their machine, on their own
server, or through a hosted server — and the same clients should be able to
talk to any compatible instance.

AUTOSEG is the first real business and the first vertical running on that
foundation.

## 2. The layers

| Layer | Scope | Does not own |
|---|---|---|
| **Workaholic** | Generic work engine: records, schemas, fields, states, relationships, validation, versioning, permissions, storage and sync contracts. UI-agnostic and local-first. | Customers, services, orders, money, professions, Brazilian fiscal rules, portals. |
| **Officina** | Application platform for operating a business: customers, providers, services, products, quotes, orders, finance, exposure policies, public/private portals, application services and the public API. | The generic record semantics (Workaholic) or the security/automation vocabulary (AUTOSEG). |
| **AUTOSEG** | First vertical and first provider: security and automation services, technical diagnosis, service orders, maintenance, equipment, reports and Brazilian requirements. Also the first public storefront. | The generic engine, the platform-wide API contract, or other providers’ data. |

The dependency direction is one-way:

```text
Workaholic  <-  Officina  <-  AUTOSEG
                           <-  other verticals
```

Workaholic must not know what a plumber, DJ, gate or service order is.
Officina may know what a customer, service, quote and order are.
AUTOSEG knows alarms, CCTV, electric fences, intercoms and AUTOSEG’s workflow.

## 3. Client surfaces

The server owns data, business rules and permissions. Clients render and
operate them through shared application services/contracts.

| Surface | Scope |
|---|---|
| **Officina Web** | Browser client for providers, clients and the public storefront. |
| **Officina GTK** | Native GNOME/Linux client, including offline-first and technical/employee use. Not required to be the primary interface. |
| **Native mobile/desktop** | Future Android, iOS and Windows clients. Same contracts, native presentation. |
| **CLI / automation** | Scripted and headless use. |
| **Third-party clients** | Any implementation that speaks the documented API and respects the same authorization rules. |

A client is not allowed to reimplement price, permission or workflow rules
differently. The contract is the authority; the UI is the adapter.

## 4. Operating modes

These are modes of the same product, not separate products:

- **Local** — one business, one machine or local network; no external service.
- **Self-hosted** — the business runs its own Officina server and controls its
  data, backups and access policy.
- **Hosted** — a managed Officina server operated by someone else, with export
  and exit rights.
- **Discoverable/federated** — independent servers expose selected public
  information and can be found by clients; no central owner of the stores.

A business can start local, move to its own server and later publish a public
presence without changing its internal records.

## 5. Public presence and management

Management and public presence share the same server and contracts, but are
different exposure surfaces.

**Management** is private: customers, finances, history, documents, employees,
permissions and internal workflow.

**Public presence** is optional and policy-driven: business profile, services,
products, portfolio, contact, quote/booking requests and the customer portal.

Exposure is per resource, not per product:

| Resource | Possible exposure |
|---|---|
| Business profile | public / link-only / private |
| Services and products | public / link-only / private |
| Prices | public / on request / private |
| Customer records | private |
| Finances and internal documents | private |
| Service history | owner and authorized customer |
| Quotes and requests | explicitly shared |

The default Officina website is a reference implementation. A business can use
it, customize it, build its own frontend, or use a third-party client — all
against the same API and rules.

AUTOSEG’s public storefront is the first implementation of this surface: a
provider’s services, prices or “sob orçamento”, cart/request flow, and optional
customer access. It is not a multi-seller marketplace and it does not host
other businesses’ stores.

## 6. Ecosystem and discovery

The ecosystem is a set of independently operated Officina-compatible servers,
not a central marketplace.

- A provider publishes only what its policy allows.
- A customer can browse public providers/services without an account when the
  provider allows it.
- A provider can require a link, a login, or keep everything private.
- A client can add a server by address, like a fediverse client, or search
  public instances when that exists.
- Search by area/globally is a discovery layer over public data, not access to
  private business records.
- A compatible server may be open source, self-hosted, hosted, or proprietary;
  interoperability is defined by the documented contract, not by the license
  of any one implementation.

Licensing, protocol specification and trademark are separate decisions. 0BSD
allows compatible proprietary implementations; it does not by itself define
interoperability.

## 7. Commercial scope

What can be sold:

- hosted Officina servers;
- maintenance, backups and monitoring;
- migration and support;
- custom modules and integrations;
- custom domains and public presence.

What is not sold: permission to use the software, or ownership of the
customer’s data. Customers must be able to export and leave.

## 8. Role of AUTOSEG

AUTOSEG is not a temporary stepping stone to be escaped. It is:

- the first real provider in the ecosystem;
- the source of requirements for Officina and Workaholic;
- the proving ground for the public storefront, permissions and workflows;
- the first reference implementation of a vertical.

The platform is extracted from AUTOSEG’s real use, not designed in the
abstract before a second consumer exists.

## 9. Related documents

- `PRODUCT_VISION.md` — product family, design principles and current state.
- `planning/OFFICINA_WEB_AND_GTK.md` — Web/GTK extraction and milestones.
- `planning/WEB_GTK_SHARED_CONTRACT.md` — application-service/presentation
  boundary.
- `planning/VISAO_MULTICLIENTE_LOCAL_FIRST.md` — multi-client and local-first
  direction.
- `operations/BRANCH_MODEL.md` — how changes move from `dev` to production.
