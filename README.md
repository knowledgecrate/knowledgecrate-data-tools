<p align="center">
  <a href="https://knowledgecrate.in"><img src="docs/assets/banner.svg" alt="KnowledgeCrate: every file tool, zero chaos" width="100%"></a>
</p>

<p align="center">
  <a href="https://knowledgecrate.in"><img src="https://img.shields.io/badge/Live_site-knowledgecrate.in-34d399?style=for-the-badge&labelColor=0b0b14" alt="Live site: knowledgecrate.in"></a>
  <a href="#-tools"><img src="https://img.shields.io/badge/Tools-86-f472b6?style=for-the-badge&labelColor=0b0b14" alt="86 tools"></a>
  <a href="#-run-it-yourself"><img src="https://img.shields.io/badge/Self--hosted-Docker_Compose-22d3ee?style=for-the-badge&labelColor=0b0b14" alt="Self-hosted with Docker Compose"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/Licence-AGPL--3.0-a78bfa?style=for-the-badge&labelColor=0b0b14" alt="Licence: AGPL-3.0"></a>
</p>

<p align="center">
  <a href="#-highlights">Highlights</a> ·
  <a href="#-tools">Tools</a> ·
  <a href="#-how-it-works">How it works</a> ·
  <a href="#-run-it-yourself">Run it yourself</a> ·
  <a href="#-documentation">Documentation</a> ·
  <a href="#-licence">Licence</a>
</p>

KnowledgeCrate is a self-hosted website for everyday file work: merge and compress PDFs, convert Office documents, resize images, format JSON and XML, and more. This repository holds the source code that runs [knowledgecrate.in](https://knowledgecrate.in).

<p align="center">
  <img src="docs/assets/home.webp" alt="The KnowledgeCrate home page with its tool search" width="90%">
</p>

## ✨ Highlights

| Feature | What you get |
|---|---|
| 🧰 **86 tools in one place** | PDF, image, Office, JSON, XML, archive, QR code, text and developer tools |
| 🔗 **Workflows** | Chain tools into one run, such as watermark → page numbers → password, with a free account; paid plans can save them to reuse |
| 🔀 **Workflow checks** | End a workflow with one check (contains words, larger than a size, more than a number of pages) that sends each file down an "If yes" or "If no" branch with its own steps |
| 📬 **Email automation** | Connect your mailbox and add rules: matching emails have their attachments, or the email itself, run through a saved workflow, and the results are emailed back to you |
| 🔒 **Private by design** | Many tools run entirely in the browser; uploaded files are deleted automatically, after 60 minutes by default |
| 🛡️ **Isolated processing** | Uploads are scanned for malware, then processed in a container without internet access |
| ⚙️ **API and webhooks** | Run jobs and workflows with an API key and get signed notifications when they finish |
| 📊 **Admin area** | Users, limits, plans, page text, security rules and system health |

<table>
  <tr>
    <td width="50%"><img src="docs/assets/workflows.webp" alt="The workflow page with ready-made workflows"></td>
    <td width="50%"><img src="docs/assets/merge-pdf.webp" alt="The Merge PDF tool"></td>
  </tr>
  <tr>
    <td align="center"><b>Workflows</b>: several tools, one run</td>
    <td align="center"><b>Merge PDF</b>: drop files and go</td>
  </tr>
</table>

## 🧰 Tools

| Category | Tools | What you can do |
|---|:---:|---|
| 📕 [PDF](https://knowledgecrate.in/pdf) | 25 | Merge, split, compress, sign, stamp, redact, protect, watermark, OCR, convert to Word and Excel |
| 🖼️ [Image](https://knowledgecrate.in/image) | 15 | Resize, compress to a size in KB, resize exam photos and signatures, crop, remove backgrounds, add text and stamps, convert, make favicons |
| 🧩 [JSON](https://knowledgecrate.in/json) | 10 | Format, validate, compare, view, convert to CSV and XML |
| 📐 [XML](https://knowledgecrate.in/xml) | 9 | Format, validate, XPath, XSD, convert to JSON |
| 🗜️ [Archive and text](https://knowledgecrate.in/archive) | 9 | Create ZIP, extract ZIP, 7z and RAR, compare and clean up text |
| 🔄 [Converters](https://knowledgecrate.in/convert) | 6 | Word, Excel, PowerPoint, HTML, web pages and text to PDF |
| 💻 [Developer](https://knowledgecrate.in/developer) | 6 | Base64, URL and HTML encoding, hashes, UUIDs, timestamps |
| 🔳 [QR and barcodes](https://knowledgecrate.in/codes) | 3 | QR codes, password-protected QR codes, barcodes |
| 🧮 [Calculators](https://knowledgecrate.in/calculators) | 3 | Units, area and shipping volume, currency |

The full list is in the [tool catalogue](docs/TOOL_CATALOGUE.md).

## 🏗️ How it works

```mermaid
flowchart LR
    B(["🌐 Browser"]) --> N["nginx<br/>web app"]
    N --> A["FastAPI<br/>API"]
    A --> C["ClamAV<br/>malware scan"]
    M(["📬 Your mailbox<br/>IMAP, read-only"]) -.->|new emails| A
    A --> P[("PostgreSQL")]
    A --> R[("Redis<br/>queue")]
    R --> W["Celery worker<br/>no internet access"]
    W --> P
    A <--> F[/"File storage<br/>deleted automatically"/]
    W <--> F

    classDef web fill:#0e7490,stroke:#22d3ee,color:#ffffff
    classDef api fill:#6d28d9,stroke:#a78bfa,color:#ffffff
    classDef data fill:#065f46,stroke:#34d399,color:#ffffff
    classDef work fill:#9d174d,stroke:#f472b6,color:#ffffff
    class B,N,M web
    class A,C api
    class P,R,F data
    class W work
```

Browser tools never send your file anywhere. For the others, the API checks and scans the upload, the worker processes it, and the result waits for download until it is deleted. The worker has no internet access, so anything that reaches outside (webhooks, emails, reading a connected mailbox) is done by the API. [Read more about the architecture](docs/ARCHITECTURE.md).

### Email automation in brief

```mermaid
flowchart LR
    E(["📨 New email"]) --> H{"Rule matches<br/>sender / subject?"}
    H -- no --> X["Only its headers<br/>were read"]
    H -- yes --> D["Download it<br/>(size-limited)"]
    D --> S["Attachments or<br/>the email as text"]
    S --> W["Your saved<br/>workflow"]
    W --> R(["📎 Results emailed<br/>to you"])

    classDef in fill:#0e7490,stroke:#22d3ee,color:#ffffff
    classDef step fill:#6d28d9,stroke:#a78bfa,color:#ffffff
    classDef out fill:#065f46,stroke:#34d399,color:#ffffff
    class E,H in
    class X,D,S,W step
    class R out
```

The mailbox is opened read-only (nothing is marked, moved or deleted), only mail that arrives after connecting is looked at, and the app password is stored encrypted. Details are in the [API reference](docs/API_REFERENCE.md#email-automation).

### Built with

<p>
  <img src="https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/Celery-37814A?style=flat-square&logo=celery&logoColor=white" alt="Celery">
  <img src="https://img.shields.io/badge/PostgreSQL_16-4169E1?style=flat-square&logo=postgresql&logoColor=white" alt="PostgreSQL">
  <img src="https://img.shields.io/badge/Redis_7-DC382D?style=flat-square&logo=redis&logoColor=white" alt="Redis">
  <img src="https://img.shields.io/badge/React_18-087EA4?style=flat-square&logo=react&logoColor=white" alt="React">
  <img src="https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white" alt="TypeScript">
  <img src="https://img.shields.io/badge/Tailwind_CSS-0E7490?style=flat-square&logo=tailwindcss&logoColor=white" alt="Tailwind CSS">
  <img src="https://img.shields.io/badge/nginx-009639?style=flat-square&logo=nginx&logoColor=white" alt="nginx">
  <img src="https://img.shields.io/badge/Docker-1D63ED?style=flat-square&logo=docker&logoColor=white" alt="Docker">
</p>

File processing uses PyMuPDF, Ghostscript, LibreOffice, Tesseract, QPDF, WeasyPrint, ONNX Runtime with the IS-Net background-removal model (Apache-2.0), pdf.js, pdf-lib and other open-source projects, each under its own licence. The handwriting fonts for typed signatures are Dancing Script, Great Vibes and Caveat (SIL Open Font License).

## 🚀 Run it yourself

You need a Linux server with Docker and Docker Compose. 4 CPU cores and 8 GB of memory are comfortable.

**1. Get the code**

```bash
git clone https://github.com/knowledgecrate/knowledgecrate-data-tools.git
cd knowledgecrate-data-tools
```

**2. Create passwords, data folders and settings**

```bash
sudo ./scripts/init-secrets.sh
cp .env.example .env && chmod 600 .env    # then edit it for your own address
```

**3. Start it and create your admin account**

```bash
docker compose up -d --build
docker compose exec -it api python -m app.cli create-superadmin --email you@example.com
```

> [!IMPORTANT]
> The server speaks plain HTTP. Put an HTTPS proxy or tunnel in front of it before opening it to the internet.

> [!NOTE]
> The address `knowledgecrate.in` also appears in page titles, links and the nginx configuration. Replace it with yours.

## 📁 What's inside

| Folder | Contents |
|---|---|
| [`backend/`](backend) | FastAPI API, Celery worker and file processors, database migrations, tests |
| [`frontend/`](frontend) | React web app |
| [`deploy/`](deploy) | nginx, PostgreSQL and cron configuration |
| [`scripts/`](scripts) | Setup, tests, deployment and backups |
| [`docs/`](docs) | Guides and reference |

## 📚 Documentation

| Use it | Run it | Understand it |
|---|---|---|
| [User guide](docs/USER_GUIDE.md) | [Deployment](docs/DEPLOYMENT.md) | [Architecture](docs/ARCHITECTURE.md) |
| [Tool catalogue](docs/TOOL_CATALOGUE.md) | [Admin guide](docs/ADMIN_GUIDE.md) | [Security](docs/SECURITY.md) |
| [API reference](docs/API_REFERENCE.md) | [Backup and restore](docs/BACKUP_RESTORE.md) | [Database schema](docs/DATABASE_SCHEMA.md) |
| | [Troubleshooting](docs/TROUBLESHOOTING.md) | [Testing](docs/TESTING.md) |

## 🛡️ Security

Found a security problem? Please report it privately, not in a public issue. The [security page](https://knowledgecrate.in/security) explains how.

## 📄 Licence

Copyright © 2026 **Rituraj Pankaj**

Licensed under the [GNU Affero General Public License, version 3](LICENSE). If you run a modified version as a service, the licence requires you to offer its source code to your users. The software comes with no warranty.

- **Name and logo:** the licence covers the code. It gives no right to use the KnowledgeCrate name or logo. Please use your own for your service.
- **Test files:** those in [`backend/tests/fixtures/archives`](backend/tests/fixtures/archives) have their own terms, described there.

<p align="center">
  <br>
  Created and maintained by <b>Rituraj Pankaj</b><br>
  <a href="https://knowledgecrate.in">knowledgecrate.in</a>
</p>
