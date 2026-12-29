# CodeSync

CodeSync is a browser based code editor for running Python, JavaScript, TypeScript, and Java. The React frontend sends code to a FastAPI backend, which runs it in an isolated Docker container.

## Team

CSE470 (Software Engineering), Section 10, Group 3, Fall 2026, BRAC University

| Name | Student ID | GitHub |
|---|---|---|
| Dania Siddique | 24241088 | [dania-siddique](https://github.com/dania-siddique) |
| Mohsina Zabin | 22101360 | [mohsinazabin-pixel](https://github.com/mohsinazabin-pixel) |
| Nafisa Tabassum | 23301207 | [Nafisa-Tabassum-Mim](https://github.com/Nafisa-Tabassum-Mim) |
| Sarida Islam | 22201065 | [Sarida-Adity](https://github.com/Sarida-Adity) |

## Class diagram

### Version 1 (planned design)

![Class diagram, version 1](backend/docs/class-diagram-v1.jpg)

### Final version (as built)

![Class diagram, final version](backend/docs/class-diagram-final.png)

The source of the final diagram is [backend/docs/class-diagram-final.mmd](backend/docs/class-diagram-final.mmd) (Mermaid).

## Requirements

- Git
- Node.js 22.13 or newer, with npm
- Python 3.11 or newer
- Docker Desktop (Windows/macOS) or Docker Engine (Linux), running locally
- Redis, running in Docker (used by Run Code)
