# Wu Wei Knowledge Garden

> Curated OKF (Ontology Knowledge Framework) knowledge bundles — open source reading lists on Taoist Philosophy, Business Automation & Systems Thinking, and Machine Learning for Practitioners.

This repository is the public face of the Wu Wei Systems knowledge graph. Each bundle is a self-contained OKF directory with entity nodes (books), concept nodes (topic overviews), and summary nodes (reading lists), all validated against the OKF v0.1 specification.

## Bundles

| Bundle | Books | Description |
|--------|-------|-------------|
| [Taoist Philosophy](./bundle-taoist-philosophy/) | 10 | From the Tao Te Ching and Zhuangzi to modern scholarly works — covers the full spectrum of philosophical and religious Taoism |
| [Business Automation & Systems Thinking](./bundle-business-automation/) | 10 | Bridges systems thinking theory (Senge, Meadows) with practical business automation (Goldratt, Ries, DevOps) |
| [Machine Learning for Practitioners](./bundle-machine-learning/) | 10 | Curated for builders — theoretical foundations (Bishop, Hastie) through practical implementation (Géron, Huyen) and MLOps |

## What is OKF?

OKF (Ontology Knowledge Framework) is a lightweight directory convention for organizing knowledge as interconnected markdown nodes:

```
bundle-<topic>/
├── index.md              # Root index with YAML frontmatter
├── log.md                # Change log
├── concepts/             # Topic overview and definitions
│   ├── index.md
│   └── <topic>.md
├── entities/             # Individual book/resource nodes
│   ├── index.md
│   └── <book-slug>.md
└── summaries/            # Reading list summaries
    ├── index.md
    └── <topic>-reading-list.md
```

Each node has validated YAML frontmatter with type, title, description, creation/update dates, tags, and source references.

## Validation

All bundles pass `okf-validator.py` with 0 errors and 0 warnings. The CI pipeline runs validation on every push:

```bash
python3 okf-validator.py bundle-taoist-philosophy/
python3 okf-validator.py bundle-business-automation/
python3 okf-validator.py bundle-machine-learning/
```

## License

The content of this repository (knowledge bundles, reading lists, and documentation) is licensed under [Creative Commons Attribution 4.0 International](./LICENSE).

The tooling scripts (`okf-validator.py`, `book_to_okf.py`, `generate-knowledge-bundle.py`) are licensed under the MIT License — see file headers for details.

## Contributing

See [CONTRIBUTING.md](./CONTRIBUTING.md) (coming soon) for guidelines on suggesting new books, improving existing entries, or adding new bundles.

## About Wu Wei Systems

[Wu Wei Systems](https://github.com/jonnjonzz73/wuwei-systems) is a business automation consultancy. The Knowledge Garden is our open-source research commons — curated reading lists that reflect our philosophy of effortless action through well-designed systems.
