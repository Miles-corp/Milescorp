import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { motion, useReducedMotion } from "framer-motion";
import {
  ArrowLeft,
  ArrowRight,
  Cable,
  CameraOff,
  CircleAlert,
  CloudOff,
  Database,
  DoorOpen,
  Download,
  Gauge,
  KeyRound,
  LogIn,
  MonitorUp,
  Network,
  Package,
  PackageCheck,
  Play,
  PlugZap,
  QrCode,
  ScanLine,
  Server,
  ShieldAlert,
  ShieldCheck,
  Terminal,
  Usb,
  Users,
  WifiOff,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { useAuth } from "../auth";

const FILM = "/assets/c8cede45891b351eefe713455640c3a7.mp4";
const POSTER = "/assets/img/poster.jpg";
const FRONT = "/assets/img/rendu-1.jpg";
const PORTS_IMG = "/assets/img/rendu-3.jpg";

const FOCUS =
  "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600 dark:focus-visible:outline-brand-100";
const CODE =
  "rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[0.85em] dark:bg-white/10";

const PORTS: { icon: LucideIcon; name: string; detail: ReactNode }[] = [
  { icon: Usb, name: "USB-C", detail: "Port USB-C, visible sur la face arrière." },
  { icon: PlugZap, name: "Alimentation 12 V", detail: "Bloc d'alimentation externe, un seul câble." },
  {
    icon: Cable,
    name: "Ethernet",
    detail: (
      <>
        Raccordement au réseau local ; l'écoute reste sur{" "}
        <code className={CODE}>127.0.0.1</code> par défaut.
      </>
    ),
  },
  { icon: MonitorUp, name: "HDMI mini", detail: "Sortie écran." },
];

const STEPS: { icon: LucideIcon; index: string; title: string; body: string }[] = [
  {
    icon: Gauge,
    index: "01",
    title: "Mesurer",
    body: "Processeur, mémoire, disque, températures : chaque valeur est lue sur la machine. Un capteur absent affiche sa raison, jamais un chiffre inventé.",
  },
  {
    icon: Database,
    index: "02",
    title: "Se souvenir",
    body: "Missions, routines et mémoire vivent dans une base locale. Le mode développeur ouvre les journaux et les détails techniques, jamais les secrets.",
  },
  {
    icon: ShieldCheck,
    index: "03",
    title: "Agir",
    body: "Une mission ne démarre qu'après confirmation explicite : le jeton est à usage unique et expire en soixante secondes. L'assistant propose, vous décidez.",
  },
];

const SPECS: { icon: LucideIcon; term: string; desc: ReactNode }[] = [
  {
    icon: Server,
    term: "Hébergement",
    desc: "La box elle-même — aucun cloud, aucun hébergeur tiers.",
  },
  {
    icon: Network,
    term: "Écoute",
    desc: (
      <>
        <code className={CODE}>127.0.0.1</code> par défaut ; l'ouverture au réseau local est une
        décision explicite, jamais un défaut.
      </>
    ),
  },
  {
    icon: Users,
    term: "Comptes",
    desc: "Créés sur la box. Deux administrateurs maximum ; les autres comptes restent utilisateurs.",
  },
  {
    icon: KeyRound,
    term: "Accès IA",
    desc: "Autorisés sur la box. L'interface n'affiche jamais la valeur d'un accès et ne reçoit jamais une clé.",
  },
  {
    icon: QrCode,
    term: "Appairage",
    desc: "Le QR du boîtier associe un téléphone ; l'appareil reste visible et révocable par un administrateur.",
  },
  {
    icon: PackageCheck,
    term: "Ressources",
    desc: "Polices, icônes et scripts servis localement ; la page ne charge rien depuis Internet.",
  },
];

function Section({
  id,
  eyebrow,
  title,
  children,
}: {
  id: string;
  eyebrow: string;
  title: string;
  children: ReactNode;
}) {
  const reduced = useReducedMotion();
  const headingId = `${id}-titre`;

  return (
    <motion.section
      id={id}
      aria-labelledby={headingId}
      initial={reduced ? false : { opacity: 0, y: 24 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.12 }}
      transition={{ duration: 0.55, ease: [0.16, 1, 0.3, 1] }}
      className="scroll-mt-20 py-12 sm:py-16"
    >
      <div className="mb-6 sm:mb-7">
        <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-brand-600 dark:text-brand-100">
          {eyebrow}
        </p>
        <h2
          id={headingId}
          className="mt-2 text-2xl font-extrabold tracking-tight text-balance sm:text-3xl"
        >
          {title}
        </h2>
      </div>
      {children}
    </motion.section>
  );
}

/**
 * Présentation publique du produit, affichée tant qu'aucune session n'est
 * ouverte. Les visuels sont les rendus du boîtier livrés avec le site ; le film
 * est servi par la box. Aucune donnée inventée, aucune ressource distante.
 */
export function PresentationPage() {
  const { me } = useAuth();
  const reduced = useReducedMotion();
  const [film, setFilm] = useState(false);
  const [filmError, setFilmError] = useState(false);
  const video = useRef<HTMLVideoElement>(null);

  useEffect(() => {
    document.title = "Miles Companion — le cockpit local de la Miles Box";
  }, []);

  useEffect(() => {
    if (!film) return;
    const element = video.current;
    if (!element) return;
    const attempt = element.play();
    if (attempt && typeof attempt.catch === "function") {
      attempt.catch(() => setFilmError(true));
    }
  }, [film]);

  return (
    <main className="relative min-h-dvh overflow-x-clip">
      <div className="pointer-events-none fixed inset-0 -z-10 overflow-hidden" aria-hidden="true">
        <span className="blob blob-indigo" />
        <span className="blob blob-cyan" />
        <span className="blob blob-coral" />
      </div>

      <div className="mx-auto w-full max-w-[1120px] px-4 pb-10 pt-4 sm:px-6 lg:px-8">
        <header className="flex items-center justify-between gap-3 border-b border-slate-900/5 pb-4 dark:border-white/5">
          <Link
            to="/"
            aria-label="Miles Companion, accueil"
            className={`flex min-h-11 items-center gap-2.5 rounded-xl ${FOCUS}`}
          >
            <img
              src="/assets/miles.svg"
              alt=""
              width={38}
              height={38}
              className="h-9 w-9 rounded-xl"
            />
            <span className="leading-tight">
              <strong className="block text-sm font-semibold tracking-tight">Miles Companion</strong>
              <small className="text-[10.5px] uppercase tracking-[0.14em] text-ink-soft dark:text-slate-400">
                cockpit local
              </small>
            </span>
          </Link>

          {me ? (
            <Link
              to="/"
              className={`glass inline-flex min-h-11 items-center gap-2 rounded-pill px-4 text-sm font-medium transition hover:-translate-y-0.5 hover:bg-white/90 dark:hover:bg-white/10 ${FOCUS}`}
            >
              <ArrowLeft size={15} aria-hidden="true" />
              Retour au cockpit
            </Link>
          ) : (
            <Link
              to="/connexion"
              className={`glass inline-flex min-h-11 items-center gap-2 rounded-pill px-4 text-sm font-medium transition hover:-translate-y-0.5 hover:bg-white/90 dark:hover:bg-white/10 ${FOCUS}`}
            >
              <LogIn size={15} aria-hidden="true" />
              Se connecter
            </Link>
          )}
        </header>

        <section
          aria-labelledby="pres-titre"
          className="grid items-center gap-10 border-b border-slate-900/5 pt-10 pb-14 dark:border-white/5 sm:pt-12 lg:grid-cols-[1.05fr_0.95fr] lg:gap-14 lg:pt-16 lg:pb-24"
        >
          <motion.div
            initial={reduced ? false : { opacity: 0, y: 18 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.55, ease: [0.16, 1, 0.3, 1] }}
          >
            <p className="inline-flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.18em] text-brand-600 dark:text-brand-100">
              <span className="h-1.5 w-1.5 rounded-full bg-brand-500" aria-hidden="true" />
              Miles Box · site local
            </p>
            <h1
              id="pres-titre"
              className="mt-3 text-[2.1rem] font-extrabold leading-[1.05] tracking-[-0.03em] text-balance sm:text-5xl lg:text-[3.4rem]"
            >
              Votre assistant tient dans une boîte, chez vous.
            </h1>
            <p className="mt-5 max-w-xl text-base leading-relaxed text-ink-soft dark:text-slate-400 sm:text-[17px]">
              Miles Companion est le cockpit de la Miles Box : il lit les capteurs réels de la
              machine, garde la mémoire des missions et laisse l'assistant agir — sous
              confirmation, sans passer par un serveur distant.
            </p>
            <div className="mt-7 flex flex-wrap gap-3">
              <Link
                to={me ? "/" : "/connexion"}
                className={`inline-flex min-h-12 items-center justify-center gap-2 rounded-pill bg-gradient-to-r from-brand-600 to-brand-700 px-6 py-3 text-sm font-semibold text-white shadow-lift transition hover:-translate-y-1 ${FOCUS}`}
              >
                <DoorOpen size={17} aria-hidden="true" />
                Ouvrir le cockpit
                <ArrowRight size={16} aria-hidden="true" />
              </Link>
              <a
                href="#pres-boitier"
                className={`glass inline-flex min-h-12 items-center justify-center gap-2 rounded-pill px-6 py-3 text-sm font-semibold transition hover:-translate-y-1 hover:bg-white/90 dark:hover:bg-white/10 ${FOCUS}`}
              >
                <Package size={16} aria-hidden="true" />
                Voir la boîte
              </a>
            </div>
            <p className="mt-6 flex items-start gap-2 text-[12.5px] leading-relaxed text-ink-soft dark:text-slate-400">
              <ShieldCheck
                size={16}
                className="mt-0.5 shrink-0 text-emerald-600 dark:text-emerald-400"
                aria-hidden="true"
              />
              <span>Aucune ressource distante · aucun compte public · aucune requête sortante</span>
            </p>
          </motion.div>

          <motion.figure
            initial={reduced ? false : { opacity: 0, scale: 0.98, y: 16 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            transition={{ duration: 0.6, delay: 0.1, ease: [0.16, 1, 0.3, 1] }}
            className="relative"
          >
            <div
              className="absolute -inset-3 rounded-[2.5rem] bg-gradient-to-tr from-brand-600/25 via-lagoon-500/20 to-coral-500/20 blur-2xl"
              aria-hidden="true"
            />
            <div className="surface relative overflow-hidden p-2">
              <div className="overflow-hidden rounded-[1.15rem] bg-slate-100 dark:bg-white/5">
                <img
                  src={FRONT}
                  alt="Rendu du boîtier Miles Box : bloc noir, grille perforée, objectif central, bouton d'alimentation et liseré lumineux cyan."
                  width={1400}
                  height={1100}
                  decoding="async"
                  className="block h-auto w-full"
                />
              </div>
              <figcaption className="px-3 pb-1 pt-3 text-xs leading-relaxed text-ink-soft dark:text-slate-400">
                Rendu du boîtier. Le cockpit tourne sur cette machine, pas ailleurs.
              </figcaption>
            </div>
          </motion.figure>
        </section>

        <Section id="pres-boitier" eyebrow="Le matériel" title="Ce que vous branchez">
          <div className="grid items-start gap-5 lg:grid-cols-[1.02fr_0.98fr]">
            <figure className="surface overflow-hidden p-2">
              <div className="overflow-hidden rounded-[1.15rem] bg-slate-100 dark:bg-white/5">
                <img
                  src={PORTS_IMG}
                  alt="Arrière du boîtier : ports USB-C, alimentation DC 12 V, Ethernet et HDMI mini, au-dessus d'une grille de ventilation."
                  width={1200}
                  height={1000}
                  loading="lazy"
                  decoding="async"
                  className="block h-auto w-full"
                />
              </div>
              <figcaption className="px-3 pb-1 pt-3 text-xs leading-relaxed text-ink-soft dark:text-slate-400">
                Face arrière du boîtier.
              </figcaption>
            </figure>

            <ul className="grid gap-3 sm:grid-cols-2">
              {PORTS.map((port) => (
                <li
                  key={port.name}
                  className="glass rounded-card p-4 transition duration-300 hover:-translate-y-1 hover:shadow-soft"
                >
                  <port.icon
                    size={18}
                    className="text-brand-600 dark:text-brand-100"
                    aria-hidden="true"
                  />
                  <strong className="mt-3 block text-sm font-semibold">{port.name}</strong>
                  <span className="mt-1 block text-xs leading-relaxed text-ink-soft dark:text-slate-400">
                    {port.detail}
                  </span>
                </li>
              ))}
            </ul>
          </div>
          <p className="mt-5 flex items-start gap-2 text-[12.5px] leading-relaxed text-ink-soft dark:text-slate-400">
            <QrCode
              size={15}
              className="mt-0.5 shrink-0 text-brand-600 dark:text-brand-100"
              aria-hidden="true"
            />
            <span>
              L'étiquette au dos porte le QR d'appairage : un scan associe le téléphone, le compte
              reste celui créé sur la box.
            </span>
          </p>
        </Section>

        <Section id="pres-fonctions" eyebrow="Ce que la box fait" title="Trois gestes, une seule boîte">
          <ol className="grid gap-4 md:grid-cols-3">
            {STEPS.map((step) => (
              <li
                key={step.title}
                className="surface flex flex-col p-6 transition duration-300 hover:-translate-y-1 hover:shadow-lift"
              >
                <div className="flex items-center justify-between gap-3">
                  <span className="grid h-11 w-11 place-items-center rounded-2xl bg-gradient-to-br from-brand-600 to-lagoon-600 text-white shadow-lift">
                    <step.icon size={20} aria-hidden="true" />
                  </span>
                  <span
                    className="text-xs font-semibold tabular-nums tracking-[0.14em] text-ink-soft dark:text-slate-400"
                    aria-hidden="true"
                  >
                    {step.index}
                  </span>
                </div>
                <h3 className="mt-5 text-lg font-bold tracking-tight">{step.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-ink-soft dark:text-slate-400">
                  {step.body}
                </p>
              </li>
            ))}
          </ol>
        </Section>

        <Section id="pres-fiche" eyebrow="La fiche" title="Ce qui reste chez vous">
          <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {SPECS.map((spec) => (
              <div
                key={spec.term}
                className="glass rounded-card p-5 transition duration-300 hover:-translate-y-1 hover:shadow-soft"
              >
                <span className="grid h-9 w-9 place-items-center rounded-xl bg-white/80 text-brand-700 shadow-soft dark:bg-white/10 dark:text-brand-100">
                  <spec.icon size={17} aria-hidden="true" />
                </span>
                <dt className="mt-4 text-[11px] font-semibold uppercase tracking-[0.14em] text-ink-soft dark:text-slate-300">
                  {spec.term}
                </dt>
                <dd className="mt-1.5 text-sm leading-relaxed text-ink-soft dark:text-slate-400">
                  {spec.desc}
                </dd>
              </div>
            ))}
          </dl>
        </Section>

        <Section id="pres-film" eyebrow="Le film" title="Quatorze secondes, sans son">
          <div className="surface overflow-hidden p-2 sm:p-3">
            <div className="relative overflow-hidden rounded-[1.15rem] bg-slate-950">
              {film ? (
                <video
                  ref={video}
                  src={FILM}
                  poster={POSTER}
                  controls
                  playsInline
                  muted
                  preload="auto"
                  onError={() => setFilmError(true)}
                  aria-label="Film de lancement, quatorze secondes, sans son"
                  className="block aspect-video w-full"
                />
              ) : (
                <button
                  type="button"
                  onClick={() => setFilm(true)}
                  aria-label="Lire le film de lancement, quatorze secondes, sans son"
                  className="group relative block w-full cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-white"
                >
                  <img
                    src={POSTER}
                    alt=""
                    width={1920}
                    height={1080}
                    loading="lazy"
                    className="aspect-video w-full object-cover transition duration-300 group-hover:brightness-110"
                  />
                  <span
                    className="absolute inset-0 bg-gradient-to-t from-slate-950/60 via-slate-950/5 to-transparent"
                    aria-hidden="true"
                  />
                  <span className="absolute inset-0 grid place-items-center" aria-hidden="true">
                    <span className="grid h-16 w-16 place-items-center rounded-full bg-white/95 text-brand-700 shadow-lift transition duration-300 group-hover:scale-105">
                      <Play size={26} fill="currentColor" />
                    </span>
                  </span>
                </button>
              )}
            </div>

            {filmError ? (
              <p
                role="status"
                className="mt-3 flex flex-wrap items-center gap-1.5 rounded-2xl bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:bg-rose-500/10 dark:text-rose-300"
              >
                <CircleAlert size={15} aria-hidden="true" />
                Le film n'a pas pu être lu sur cet appareil. Le télécharger ?{" "}
                <a
                  href={FILM}
                  download
                  className="inline-flex items-center gap-1 font-semibold underline underline-offset-2"
                >
                  <Download size={14} aria-hidden="true" />
                  fichier MP4
                </a>
              </p>
            ) : null}

            <p className="px-3 py-4 text-[12.5px] leading-relaxed text-ink-soft dark:text-slate-400">
              Quatorze secondes, sans son. L'ouverture du site le joue une fois par session,
              toujours interruptible ; ici, il ne démarre qu'au clic. Sous « mouvement réduit »,
              l'affiche seule reste.
            </p>
          </div>
        </Section>

        <motion.section
          id="pres-limites"
          aria-labelledby="pres-limites-titre"
          initial={reduced ? false : { opacity: 0, y: 24 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true, amount: 0.12 }}
          transition={{ duration: 0.55, ease: [0.16, 1, 0.3, 1] }}
          className="scroll-mt-20 py-12 sm:py-16"
        >
          <div className="surface overflow-hidden">
            <div className="grid gap-6 p-6 sm:p-8 lg:grid-cols-[0.8fr_1.2fr] lg:items-center">
              <div>
                <p className="inline-flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.18em] text-amber-700 dark:text-amber-300">
                  <ShieldAlert size={14} aria-hidden="true" />
                  Limites assumées
                </p>
                <h2
                  id="pres-limites-titre"
                  className="mt-2 text-2xl font-extrabold tracking-tight text-balance sm:text-3xl"
                >
                  Ce qu'elle ne fait pas
                </h2>
              </div>

              <ul className="space-y-3">
                <li className="flex gap-3 rounded-2xl border border-slate-900/5 bg-white/60 p-4 dark:border-white/5 dark:bg-white/[0.03]">
                  <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-amber-50 text-amber-700 dark:bg-amber-500/10 dark:text-amber-300">
                    <CloudOff size={17} aria-hidden="true" />
                  </span>
                  <div>
                    <strong className="block text-sm font-semibold">Aucun cloud</strong>
                    <span className="mt-0.5 block text-xs leading-relaxed text-ink-soft dark:text-slate-400">
                      Le site, les missions et la mémoire vivent sur la box : aucun hébergeur tiers.
                    </span>
                  </div>
                </li>
                <li className="flex gap-3 rounded-2xl border border-slate-900/5 bg-white/60 p-4 dark:border-white/5 dark:bg-white/[0.03]">
                  <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-amber-50 text-amber-700 dark:bg-amber-500/10 dark:text-amber-300">
                    <WifiOff size={17} aria-hidden="true" />
                  </span>
                  <div>
                    <strong className="block text-sm font-semibold">
                      Aucune écoute réseau par défaut
                    </strong>
                    <span className="mt-0.5 block text-xs leading-relaxed text-ink-soft dark:text-slate-400">
                      L'écoute reste sur <code className={CODE}>127.0.0.1</code> ; l'ouverture au
                      réseau local est une décision explicite, jamais un défaut.
                    </span>
                  </div>
                </li>
                <li className="flex gap-3 rounded-2xl border border-slate-900/5 bg-white/60 p-4 dark:border-white/5 dark:bg-white/[0.03]">
                  <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-amber-50 text-amber-700 dark:bg-amber-500/10 dark:text-amber-300">
                    <CameraOff size={17} aria-hidden="true" />
                  </span>
                  <div>
                    <strong className="block text-sm font-semibold">
                      Aucune caméra du site en http local
                    </strong>
                    <span className="mt-0.5 block text-xs leading-relaxed text-ink-soft dark:text-slate-400">
                      Le navigateur l'interdit ; le QR se scanne avec l'appareil photo du
                      téléphone.
                    </span>
                  </div>
                </li>
              </ul>
            </div>
          </div>
        </motion.section>

        <Section id="pres-demarrer" eyebrow="Démarrer" title="Associer un téléphone">
          <ol className="grid gap-4 lg:grid-cols-3">
            <li className="surface flex flex-col p-6">
              <div className="flex items-center justify-between gap-3">
                <span className="grid h-10 w-10 place-items-center rounded-2xl bg-brand-50 text-brand-700 dark:bg-brand-600/20 dark:text-brand-100">
                  <Terminal size={18} aria-hidden="true" />
                </span>
                <span
                  className="text-xs font-semibold tabular-nums tracking-[0.14em] text-ink-soft dark:text-slate-400"
                  aria-hidden="true"
                >
                  01
                </span>
              </div>
              <h3 className="mt-4 text-base font-bold tracking-tight">Générer le QR</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-ink-soft dark:text-slate-400">
                Depuis la box, avec l'adresse du réseau local.
              </p>
              <code className="mt-4 block min-w-0 overflow-x-auto rounded-xl bg-slate-950 px-3 py-2.5 font-mono text-[11px] leading-relaxed text-slate-100">
                python -m app.interface.companion.pairing qr --out box-qr.png
              </code>
            </li>

            <li className="surface flex flex-col p-6">
              <div className="flex items-center justify-between gap-3">
                <span className="grid h-10 w-10 place-items-center rounded-2xl bg-brand-50 text-brand-700 dark:bg-brand-600/20 dark:text-brand-100">
                  <ScanLine size={18} aria-hidden="true" />
                </span>
                <span
                  className="text-xs font-semibold tabular-nums tracking-[0.14em] text-ink-soft dark:text-slate-400"
                  aria-hidden="true"
                >
                  02
                </span>
              </div>
              <h3 className="mt-4 text-base font-bold tracking-tight">Le coller au dos</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-ink-soft dark:text-slate-400">
                Avec l'appareil photo du téléphone. En <code className={CODE}>http</code> local, le
                navigateur interdit la caméra du site : celle du téléphone suffit.
              </p>
            </li>

            <li className="surface flex flex-col p-6">
              <div className="flex items-center justify-between gap-3">
                <span className="grid h-10 w-10 place-items-center rounded-2xl bg-brand-50 text-brand-700 dark:bg-brand-600/20 dark:text-brand-100">
                  <LogIn size={18} aria-hidden="true" />
                </span>
                <span
                  className="text-xs font-semibold tabular-nums tracking-[0.14em] text-ink-soft dark:text-slate-400"
                  aria-hidden="true"
                >
                  03
                </span>
              </div>
              <h3 className="mt-4 text-base font-bold tracking-tight">Se connecter</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-ink-soft dark:text-slate-400">
                Avec le compte créé sur la box. L'appairage associe l'appareil, il ne donne aucun
                accès à lui seul.
              </p>
              <Link
                to="/connexion"
                className={`mt-5 inline-flex min-h-11 w-fit items-center gap-2 rounded-pill border border-slate-900/10 bg-white/70 px-4 text-sm font-medium transition hover:-translate-y-1 hover:bg-white dark:border-white/10 dark:bg-white/5 dark:hover:bg-white/10 ${FOCUS}`}
              >
                <LogIn size={15} aria-hidden="true" />
                Se connecter
              </Link>
            </li>
          </ol>
        </Section>

        <footer className="mt-4 flex flex-col gap-3 border-t border-slate-900/5 py-8 text-xs text-ink-soft dark:border-white/5 dark:text-slate-400 sm:flex-row sm:items-center sm:justify-between">
          <p>Miles Companion · Miles Box · site local, aucune ressource distante</p>
          <div className="flex flex-wrap items-center gap-1">
            <Link
              to="/connexion"
              className={`inline-flex min-h-11 items-center rounded-pill px-3 transition hover:bg-white/70 hover:text-ink dark:hover:bg-white/5 dark:hover:text-white ${FOCUS}`}
            >
              Connexion
            </Link>
            <a
              href="#pres-fiche"
              className={`inline-flex min-h-11 items-center rounded-pill px-3 transition hover:bg-white/70 hover:text-ink dark:hover:bg-white/5 dark:hover:text-white ${FOCUS}`}
            >
              Fiche technique
            </a>
          </div>
        </footer>
      </div>
    </main>
  );
}
