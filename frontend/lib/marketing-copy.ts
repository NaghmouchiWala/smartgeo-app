import type { MarketingLocale } from "@/lib/marketing-locale"

const copy = {
  en: {
    header: {
      nav: {
        howItWorks: "How it works",
        features: "Features",
        integrations: "Integrations",
        pricing: "Pricing",
        faq: "FAQ",
      },
      auth: {
        dashboard: "Dashboard",
        logout: "Logout",
        completeSetup: "Complete setup",
        signIn: "Sign In",
        startFreeTrial: "Start Free Trial",
        startFree: "Start Free",
        setup: "Setup",
        hi: "Hi",
        account: "Account",
      },
    },
    hero: {
      badge: "SEO + GEO Automation",
      title: "AI-First SEO & GEO Automation",
      highlight: "100% powered by AI agents",
      subtitle: "From SEO rankings to GEO - optimization for generative search visibility.",
      flow: ["Crawl", "Detect issues", "Score by impact", "Propose actions", "Approval queue", "Apply or export"],
      primaryCta: "Start Free Audit",
      secondaryCta: "Request a Demo",
    },
    statBanner: {
      pagesOptimized: "pages optimized",
      hoursPrefix: "Hours",
      hoursHighlight: "not",
      hoursSuffix: "weeks",
      caption: "AI-powered optimization at scale",
    },
    search: {
      titleLine1: "Search is everywhere",
      titleLine2: "now",
      badge: "The Shift Is Already Happening",
      lead: "Google is no longer the only gatekeeper.",
      paragraph1:
        "AI assistants, generative search engines, and intelligent platforms are redefining how brands are discovered. This shift requires optimization for both traditional SEO and Generative Engine Optimization (GEO).",
      paragraph2:
        "GEO focuses on proxy metrics: answer-first content structure, entity coverage, and citation readiness. These signals improve relevance across AI-assisted discovery without guaranteeing specific citations.",
      paragraph3: "This new era demands smarter systems, better signals, and human judgment at the core.",
      emphasis1: "Search is becoming everywhere.",
      emphasis2: "SEO + GEO is becoming decision intelligence.",
      closingLead: "That's why we built an AI-first SEO + GEO platform.",
      closingText: "To help teams navigate the future of search with clarity, scale, and impact.",
      cta: "Book a demo",
    },
    proof: {
      heading: "Designed for e-commerce at scale",
      subheading: "Built for teams who need reliability, transparency, and control over their SEO operations.",
      compatibleLabel: "Compatible:",
      cards: [
        {
          title: "Works with large catalogs",
          description: "Designed to handle 100K+ pages without performance degradation.",
        },
        {
          title: "GEO proxy metrics",
          description: "Track answer-first readiness, entity coverage, and citation readiness without black-box promises.",
        },
        {
          title: "Explainable scoring",
          description: "Every recommendation includes the rule that triggered it and confidence level.",
        },
        {
          title: "History & traceability",
          description: "Full audit log of all actions, approvals, and deployments for compliance.",
        },
      ],
    },
    how: {
      heading: "How it works",
      subheading: "From audit to deployment in four transparent steps.",
      stepLabel: "Step",
      steps: [
        {
          title: "Deep Audit",
          description: "Structured crawl analyzing meta tags, schema markup, canonicals, pagination, and more.",
        },
        {
          title: "Revenue Prioritization",
          description: "Cross-reference GSC + GA4 data to estimate the business impact of each fix.",
        },
        {
          title: "Human Validation",
          description: "Every recommended action passes through a validation queue before deployment.",
        },
        {
          title: "Controlled Deployment",
          description: "Deploy via API, CMS connector, or export as CSV / Git PR. You stay in control.",
        },
      ],
    },
    dashboard: {
      heading: "A dashboard built for control",
      subheading: "See everything at a glance. Review SEO + GEO insights (proxy-based), validate recommendations, and deploy with confidence.",
      windowTitle: "SmartGEO Dashboard",
      syncing: "Syncing...",
      lastAudit: "Last audit: 2h ago",
      topIssues: "Top Issues",
      validationQueue: "Validation Queue",
      mockDisclaimer: "Mock interface for demo purposes only",
      ruleLabel: "Rule",
      confidenceLabel: "Confidence",
      legends: {
        proposed: "Proposed",
        approved: "Approved",
        applied: "Applied",
        rejected: "Rejected",
      },
      table: {
        type: "Type",
        severity: "Severity",
        affectedUrls: "Affected URLs",
        priorityScore: "Priority Score",
      },
      severities: {
        high: "High",
        medium: "Medium",
        low: "Low",
      },
      kpis: {
        pagesScanned: "Pages scanned",
        issuesFound: "Issues found",
        avgHealthScore: "Avg. health score",
        issuesChange: "-12% vs last audit",
        scoreChange: "+4 pts",
      },
      issues: [
        "Missing meta description",
        "Duplicate title tags",
        "Broken internal links",
        "Missing alt text",
      ],
      queueActions: {
        metaDescriptions: "Add meta descriptions to 456 product pages",
        deduplicateTitles: "Deduplicate title tags on category pages",
        brokenLinks: "Fix 89 broken internal links",
        addAltText: "Add alt text to 312 product images",
        reject: "Reject",
        approve: "Approve",
      },
    },
    ai: {
      heading: "AI-assisted analysis.",
      headingAccent: "Explainable decisions.",
      description:
        "We use lightweight NLP and deterministic rules to analyze your site. No content is ever injected without your explicit validation. Every score has a clear explanation. GEO insights are proxy indicators, not guaranteed AI citations.",
      bullets: [
        "Rule-based analysis with transparent scoring methodology",
        "No generative AI content - recommendations only",
        "Full audit trail for compliance and governance",
      ],
      features: [
        {
          title: "Explainable scoring (0-100)",
          description: "Every recommendation comes with a detailed breakdown of why it matters.",
        },
        {
          title: "No uncontrolled generation",
          description: "Our system uses deterministic rules and light NLP - never injects content without approval.",
        },
        {
          title: "Human-in-the-loop by design",
          description: "Every action requires validation. You review, approve, and control deployment.",
        },
      ],
    },
    integrations: {
      heading: "Built for real e-commerce ecosystems",
      subheading: "Native integrations with the platforms your team already uses.",
    },
    pricing: {
      heading: "Transparent pricing",
      subheading: "Choose the plan that fits your catalog size and team needs.",
      mostPopular: "Most Popular",
      perMonth: "/ month",
      startingFrom: "Starting from",
      indicative: "Indicative pricing. Final pricing depends on catalog size and integrations.",
      plans: [
        {
          name: "Starter",
          price: "500 DT",
          description: "For growing catalogs",
          features: ["Up to 1,000 pages", "1 project", "Weekly crawl", "Core SEO + GEO audit", "CSV export", "Email support"],
          cta: "Get Started",
          highlighted: false,
          custom: false,
          sales: false,
        },
        {
          name: "Growth",
          price: "1500 DT",
          description: "For serious e-commerce teams",
          features: [
            "Up to 10,000 pages",
            "Up to 5 projects",
            "Daily crawl",
            "Advanced action prioritization",
            "GSC integration",
            "API + CMS connectors (read-only)",
            "Priority support",
          ],
          cta: "Get Started",
          highlighted: true,
          custom: false,
          sales: false,
        },
        {
          name: "Enterprise",
          price: "Custom pricing",
          description: "High-volume catalogs & governance",
          features: [
            "Unlimited pages",
            "Unlimited projects",
            "Real-time monitoring",
            "Custom integrations",
            "SSO + audit logs",
            "Dedicated account manager",
            "SLA guarantee",
          ],
          cta: "Contact Sales",
          highlighted: false,
          custom: true,
          sales: true,
        },
      ],
    },
    faq: {
      heading: "Frequently asked questions",
      subheading: "Everything you need to know about SmartGEO.",
      items: [
        {
          question: "What is GEO and how do you measure it?",
          answer:
            "GEO (Generative Engine Optimization) is optimization for AI-powered search engines and assistants. We measure it using proxy indicators: answer-first content structure, entity coverage, structured data completeness, and source quality signals. These metrics improve your content's relevance for AI systems, but we do not guarantee specific citations or rankings in generative search results.",
        },
        {
          question: "Do you apply changes automatically?",
          answer:
            "No. SmartGEO never applies changes without your explicit approval. Every recommendation passes through a validation queue where you can review, approve, or reject each action. You maintain full control over what gets deployed to your site.",
        },
        {
          question: "Which CMS platforms are supported?",
          answer:
            "We support Shopify, WooCommerce, PrestaShop, Adobe Commerce (Magento), and headless architectures like Next.js. Our API and CSV exports also allow integration with custom setups. Enterprise customers can request custom CMS connectors.",
        },
        {
          question: "How is the revenue impact calculated?",
          answer:
            "We cross-reference your Google Search Console impressions and click data with Google Analytics 4 revenue data. For each SEO issue, we estimate the traffic uplift potential based on ranking improvements and multiply by your historical conversion rate and average order value.",
        },
        {
          question: "Is this based on generative AI?",
          answer:
            "SmartGEO combines deterministic rules and lightweight NLP with controlled AI-assisted GEO proxy evaluations. We do not auto-generate or auto-publish content, and every recommendation remains explainable, reviewable, and approval-based.",
        },
      ],
    },
    footer: {
      tagline: "SEO + GEO optimization platform.",
      product: "Product",
      company: "Company",
      legal: "Legal",
      links: {
        howItWorks: "How it works",
        features: "Features",
        integrations: "Integrations",
        pricing: "Pricing",
        about: "About",
        blog: "Blog",
        careers: "Careers",
        contact: "Contact",
        privacy: "Privacy",
        security: "Security",
        terms: "Terms",
      },
      rights: "All rights reserved.",
    },
  },
  fr: {
    header: {
      nav: {
        howItWorks: "Comment ça marche",
        features: "Fonctionnalités",
        integrations: "Intégrations",
        pricing: "Tarifs",
        faq: "FAQ",
      },
      auth: {
        dashboard: "Dashboard",
        logout: "Déconnexion",
        completeSetup: "Terminer la configuration",
        signIn: "Se connecter",
        startFreeTrial: "Essai gratuit",
        startFree: "Essai gratuit",
        setup: "Configurer",
        hi: "Bonjour",
        account: "Compte",
      },
    },
    hero: {
      badge: "Automatisation SEO + GEO",
      title: "Automatisation SEO & GEO pensée pour l'IA",
      highlight: "100% pilotée par des agents IA",
      subtitle: "Du référencement SEO au GEO : optimisez votre visibilité dans les moteurs génératifs.",
      flow: ["Crawler", "Détecter les problèmes", "Noter par impact", "Proposer des actions", "File de validation", "Appliquer ou exporter"],
      primaryCta: "Lancer un audit gratuit",
      secondaryCta: "Demander une démo",
    },
    statBanner: {
      pagesOptimized: "pages optimisées",
      hoursPrefix: "En quelques",
      hoursHighlight: "heures.",
      hoursSuffix: "",
      caption: "Optimisation IA à grande échelle",
    },
    search: {
      titleLine1: "La recherche est partout",
      titleLine2: "désormais",
      badge: "Le basculement est déjà en cours",
      lead: "Google n'est plus le seul point d'entrée.",
      paragraph1:
        "Les assistants IA, les moteurs génératifs et les plateformes intelligentes redéfinissent la découverte des marques. Cette transition impose d'optimiser à la fois le SEO classique et la Generative Engine Optimization (GEO).",
      paragraph2:
        "Le GEO s'appuie sur des signaux proxy : structure answer-first, couverture des entités et capacité à être cité. Ces signaux améliorent la pertinence dans les parcours assistés par IA, sans promettre des citations précises.",
      paragraph3: "Cette nouvelle ère exige des systèmes plus intelligents, de meilleurs signaux et un vrai jugement humain au centre.",
      emphasis1: "La recherche devient omniprésente.",
      emphasis2: "Le SEO + GEO devient une intelligence de décision.",
      closingLead: "C'est pour cela que nous avons construit une plateforme SEO + GEO pensée pour l'IA.",
      closingText: "Pour aider les équipes à aborder l'avenir de la recherche avec clarté, échelle et impact.",
      cta: "Réserver une démo",
    },
    proof: {
      heading: "Pensé pour l'e-commerce à grande échelle",
      subheading: "Conçu pour les équipes qui ont besoin de fiabilité, de transparence et de contrôle sur leurs opérations SEO.",
      compatibleLabel: "Compatible :",
      cards: [
        {
          title: "Compatible avec les gros catalogues",
          description: "Conçu pour gérer plus de 100K pages sans dégradation des performances.",
        },
        {
          title: "Métriques GEO proxy",
          description: "Suivez la readiness answer-first, la couverture des entités et la capacité à être cité sans promesses opaques.",
        },
        {
          title: "Scoring explicable",
          description: "Chaque recommandation inclut la règle qui l'a déclenchée et son niveau de confiance.",
        },
        {
          title: "Historique & traçabilité",
          description: "Journal complet des actions, validations et déploiements pour la conformité.",
        },
      ],
    },
    how: {
      heading: "Comment ça marche",
      subheading: "De l'audit au déploiement en quatre étapes transparentes.",
      stepLabel: "Étape",
      steps: [
        {
          title: "Audit profond",
          description: "Un crawl structuré qui analyse les balises meta, les schémas, les canonicals, la pagination, et plus encore.",
        },
        {
          title: "Priorisation business",
          description: "Croisez les données GSC + GA4 pour estimer l'impact métier de chaque correction.",
        },
        {
          title: "Validation humaine",
          description: "Chaque action recommandée passe dans une file de validation avant déploiement.",
        },
        {
          title: "Déploiement contrôlé",
          description: "Déployez via API, connecteur CMS ou export CSV / Git PR. Vous gardez la main.",
        },
      ],
    },
    dashboard: {
      heading: "Un dashboard conçu pour garder le contrôle",
      subheading: "Voyez l'essentiel d'un coup d'œil. Analysez les insights SEO + GEO, validez les recommandations et déployez en confiance.",
      windowTitle: "Dashboard SmartGEO",
      syncing: "Synchronisation...",
      lastAudit: "Dernier audit : il y a 2 h",
      topIssues: "Principaux problèmes",
      validationQueue: "File de validation",
      mockDisclaimer: "Interface de démonstration à titre illustratif",
      ruleLabel: "Règle",
      confidenceLabel: "Confiance",
      legends: {
        proposed: "Proposée",
        approved: "Approuvée",
        applied: "Appliquée",
        rejected: "Rejetée",
      },
      table: {
        type: "Type",
        severity: "Sévérité",
        affectedUrls: "URLs touchées",
        priorityScore: "Score de priorité",
      },
      severities: {
        high: "Élevée",
        medium: "Moyenne",
        low: "Faible",
      },
      kpis: {
        pagesScanned: "Pages scannées",
        issuesFound: "Problèmes détectés",
        avgHealthScore: "Score santé moyen",
        issuesChange: "-12% vs dernier audit",
        scoreChange: "+4 pts",
      },
      issues: [
        "Meta description manquante",
        "Balises title dupliquées",
        "Liens internes cassés",
        "Alt text manquant",
      ],
      queueActions: {
        metaDescriptions: "Ajouter des meta descriptions à 456 pages produit",
        deduplicateTitles: "Dédupliquer les balises title sur les pages catégorie",
        brokenLinks: "Corriger 89 liens internes cassés",
        addAltText: "Ajouter des alt text à 312 images produit",
        reject: "Rejeter",
        approve: "Approuver",
      },
    },
    ai: {
      heading: "Analyse assistée par IA.",
      headingAccent: "Décisions explicables.",
      description:
        "Nous utilisons un NLP léger et des règles déterministes pour analyser votre site. Aucun contenu n'est injecté sans votre validation explicite. Chaque score peut être expliqué. Les insights GEO restent des indicateurs proxy, pas des citations IA garanties.",
      bullets: [
        "Analyse basée sur des règles avec une méthodologie de scoring transparente",
        "Pas de contenu génératif auto-publié - recommandations uniquement",
        "Piste d'audit complète pour la conformité et la gouvernance",
      ],
      features: [
        {
          title: "Scoring explicable (0-100)",
          description: "Chaque recommandation est accompagnée d'un détail clair sur son importance.",
        },
        {
          title: "Aucune génération incontrôlée",
          description: "Le système s'appuie sur des règles déterministes et un NLP léger - jamais d'injection sans validation.",
        },
        {
          title: "L'humain reste dans la boucle",
          description: "Chaque action demande une validation. Vous relisez, approuvez et gardez le contrôle du déploiement.",
        },
      ],
    },
    integrations: {
      heading: "Conçu pour les vrais écosystèmes e-commerce",
      subheading: "Des intégrations natives avec les plateformes que votre équipe utilise déjà.",
    },
    pricing: {
      heading: "Tarification transparente",
      subheading: "Choisissez l'offre adaptée à la taille de votre catalogue et à votre équipe.",
      mostPopular: "La plus choisie",
      perMonth: "/ mois",
      startingFrom: "À partir de",
      indicative: "Tarifs indicatifs. Le tarif final dépend de la taille du catalogue et des intégrations.",
      plans: [
        {
          name: "Starter",
          price: "500 DT",
          description: "Pour les catalogues en croissance",
          features: ["Jusqu'à 1 000 pages", "1 projet", "Crawl hebdomadaire", "Audit SEO + GEO essentiel", "Export CSV", "Support e-mail"],
          cta: "Commencer",
          highlighted: false,
          custom: false,
          sales: false,
        },
        {
          name: "Growth",
          price: "1500 DT",
          description: "Pour les équipes e-commerce ambitieuses",
          features: [
            "Jusqu'à 10 000 pages",
            "Jusqu'à 5 projets",
            "Crawl quotidien",
            "Priorisation avancée des actions",
            "Intégration GSC",
            "API + connecteurs CMS (lecture seule)",
            "Support prioritaire",
          ],
          cta: "Commencer",
          highlighted: true,
          custom: false,
          sales: false,
        },
        {
          name: "Enterprise",
          price: "Tarif sur mesure",
          description: "Pour les catalogues volumineux & la gouvernance",
          features: [
            "Pages illimitées",
            "Projets illimités",
            "Monitoring en temps réel",
            "Intégrations sur mesure",
            "SSO + journaux d'audit",
            "Account manager dédié",
            "Garantie SLA",
          ],
          cta: "Contacter l'équipe",
          highlighted: false,
          custom: true,
          sales: true,
        },
      ],
    },
    faq: {
      heading: "Questions fréquentes",
      subheading: "Tout ce qu'il faut savoir sur SmartGEO.",
      items: [
        {
          question: "Qu'est-ce que le GEO et comment le mesurez-vous ?",
          answer:
            "Le GEO (Generative Engine Optimization) correspond à l'optimisation pour les moteurs de recherche et assistants alimentés par l'IA. Nous le mesurons à partir d'indicateurs proxy : structure answer-first, couverture des entités, complétude des données structurées et qualité des sources. Ces métriques améliorent la pertinence de votre contenu pour les systèmes IA, sans garantir de citations précises ni de classement spécifique dans les résultats génératifs.",
        },
        {
          question: "Appliquez-vous les changements automatiquement ?",
          answer:
            "Non. SmartGEO n'applique jamais de changement sans votre accord explicite. Chaque recommandation passe dans une file de validation où vous pouvez relire, approuver ou rejeter chaque action. Vous gardez le contrôle complet sur ce qui est déployé sur votre site.",
        },
        {
          question: "Quels CMS sont pris en charge ?",
          answer:
            "Nous prenons en charge Shopify, WooCommerce, PrestaShop, Adobe Commerce (Magento) et les architectures headless comme Next.js. Nos API et exports CSV permettent aussi l'intégration avec des environnements sur mesure. Les clients Enterprise peuvent demander des connecteurs CMS spécifiques.",
        },
        {
          question: "Comment calculez-vous l'impact business ?",
          answer:
            "Nous croisons les impressions et clics Google Search Console avec les revenus Google Analytics 4. Pour chaque problème SEO, nous estimons le potentiel de gain de trafic en fonction des améliorations de position, puis nous le multiplions par votre taux de conversion historique et votre panier moyen.",
        },
        {
          question: "Est-ce basé sur l'IA générative ?",
          answer:
            "SmartGEO combine des règles déterministes et un NLP léger avec des évaluations GEO assistées par IA et contrôlées. Nous ne générons ni ne publions automatiquement de contenu, et chaque recommandation reste explicable, relisible et soumise à approbation.",
        },
      ],
    },
    footer: {
      tagline: "Plateforme d'optimisation SEO + GEO.",
      product: "Produit",
      company: "Entreprise",
      legal: "Légal",
      links: {
        howItWorks: "Comment ça marche",
        features: "Fonctionnalités",
        integrations: "Intégrations",
        pricing: "Tarifs",
        about: "À propos",
        blog: "Blog",
        careers: "Carrières",
        contact: "Contact",
        privacy: "Confidentialité",
        security: "Sécurité",
        terms: "Conditions",
      },
      rights: "Tous droits réservés.",
    },
  },
} as const

export function getMarketingCopy(locale: MarketingLocale) {
  return copy[locale]
}

