interface ScoreMeterProps {
  trustScore: number;
  compatScore: number;
}

function tone(score: number): 'good' | 'warn' | 'bad' {
  if (score >= 7.0) return 'good';
  if (score >= 4.5) return 'warn';
  return 'bad';
}

export function ScoreMeter({ trustScore, compatScore }: ScoreMeterProps) {
  const tTone = tone(trustScore);
  const cTone = tone(compatScore);

  return (
    <div className="score-box" aria-label={`Надёжность ${trustScore} из 10, совместимость ${compatScore} из 10`}>
      <div className="score-row">
        <span className="score-label">Trust</span>
        <div className="score-track">
          <div className={`score-fill ${tTone}`} style={{ width: `${Math.min(100, trustScore * 10)}%` }} />
        </div>
        <span className={`score-val ${tTone}`}>{trustScore.toFixed(1)}</span>
      </div>
      <div className="score-row">
        <span className="score-label">Compat</span>
        <div className="score-track">
          <div className={`score-fill ${cTone}`} style={{ width: `${Math.min(100, compatScore * 10)}%` }} />
        </div>
        <span className={`score-val ${cTone}`}>{compatScore.toFixed(1)}</span>
      </div>
    </div>
  );
}
