import { useQuery } from '@tanstack/react-query'
import { api } from '../../api/client'
import { useApp } from '../../state/store'

/**
 * Invented systems only: grade the discovered graph against the hidden wiring. The engine never sees this;
 * the server computes it in evaluate/ after the fact, so the judge can check the engine's homework.
 */
export function AnswerKey() {
  const { playground, sessionId, graph } = useApp()
  const truth = useQuery({
    queryKey: ['truth', sessionId, graph?.rev],
    queryFn: () => api.truthScore(sessionId!),
    enabled: !!playground && !!sessionId && !!graph,
  })
  if (!playground) return null
  const label = (id: string) => graph?.nodes.find((n) => n.id === id)?.label ?? id
  const t = truth.data
  const missed = t?.missed ?? []
  const foundTrue = t ? t.n_true - missed.length : 0
  const correct = t ? Math.round(t.precision * t.n_found) : 0
  const real = t && t.ancestral_precision != null ? Math.round(t.ancestral_precision * t.n_found) : null

  return (
    <section aria-label="Answer key" className="border-t border-rule py-4">
      <h2 className="text-sm text-ink-2">Answer key</h2>
      <p className="mt-1 text-sm">
        This system was invented at random (seed {playground.seed}, {playground.nVariables} variables).
        The engine never saw how it is wired. Here is its graph checked against the hidden wiring.
      </p>
      {!graph && <p className="mt-2 text-sm text-ink-2">Waiting for the engine to finish learning.</p>}
      {truth.isError && <p className="mt-2 text-sm text-ink-2">The answer key is not available for this session.</p>}
      {t && (
        <>
          <p className="mt-3 text-sm">
            <span className="num text-xl">{foundTrue}</span>
            <span className="text-ink-2"> of </span>
            <span className="num text-xl">{t.n_true}</span>
            <span className="text-ink-2"> true links found</span>
          </p>
          <svg width="100%" height={12} role="img" aria-label={`${foundTrue} of ${t.n_true} true links found`} className="mt-1">
            {Array.from({ length: t.n_true }, (_, i) => (
              <rect key={i} x={i * 14 + 1} y={1} width={10} height={10} rx={1}
                fill={i < foundTrue ? 'var(--color-cause)' : 'none'} stroke="var(--color-cause)" strokeWidth={1.5} />
            ))}
          </svg>
          <p className="mt-2 text-sm">
            {correct} of {t.n_found} links it drew are direct links
            {real !== null && <>; {real} of {t.n_found} are real causes, direct or through another variable</>}.
          </p>
          {missed.length > 0 && (
            <details className="mt-2 text-sm">
              <summary className="cursor-pointer text-ink-2">Links it missed</summary>
              <ul className="mt-1 space-y-0.5">
                {missed.map(([s, d]) => <li key={s + d}>{label(s)} drives {label(d)}</li>)}
              </ul>
            </details>
          )}
        </>
      )}
    </section>
  )
}
