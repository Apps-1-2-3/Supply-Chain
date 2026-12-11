import Link from 'next/link';
import { BarChart3, Leaf } from 'lucide-react';
import { evaluation as e } from './metrics';
import '../pricing.css';
import './evaluation.css';

export const metadata = { title: 'Model evaluation | MarginOS' };

export default function ModelEvaluation() {
  return (
    <div className="retailer-shell">
      <header className="retailer-header">
        <Link href="/" className="brand"><span className="brand-icon"><Leaf size={22}/></span>MarginOS <span>Milk</span></Link>
        <nav aria-label="Study navigation">
          <Link href="/">Pricing desk</Link>
          <Link href="/#evidence">Customer demand evidence</Link>
          <Link href="/model-evaluation" className="active" aria-current="page">Model evaluation</Link>
        </nav>
      </header>
      <div className="retailer-body evaluation-body">
        <div className="page-title">
          <div><div className="eyebrow green">MARGINOS / MODEL PERFORMANCE</div><h1>Model evaluation</h1><p>{e.modelName}</p></div>
          <span className="scenario-pill">Evaluation metrics</span>
        </div>

        <div className="evaluation-cards">
          <section className="card evaluation-primary">
            <div className="eyebrow">R² · COEFFICIENT OF DETERMINATION</div>
            <strong className="evaluation-value">{e.rSquared.toFixed(3)}</strong>
            <p>Agreement between predicted and observed sales on the held-out test set. Higher is better; R² can be negative.</p>
          </section>
          <section className="card">
            <div className="eyebrow">MAE · MEAN ABSOLUTE ERROR</div>
            <strong className="evaluation-value">{e.mae.toFixed(2)}</strong>
            <p>{e.quantityUnit} · average absolute prediction error. Lower is better.</p>
          </section>
          <section className="card">
            <div className="eyebrow">RMSE · ROOT MEAN SQUARED ERROR</div>
            <strong className="evaluation-value">{e.rmse.toFixed(2)}</strong>
            <p>{e.quantityUnit} · gives larger errors more weight. Lower is better.</p>
          </section>
        </div>

        <section className="card">
          <div className="card-head"><h2><BarChart3 size={22}/> Model and baseline comparison</h2></div>
          <div className="table-scroll"><table>
            <thead><tr><th>Model</th><th>R² ↑</th><th>MAE ↓</th><th>RMSE ↓</th></tr></thead>
            <tbody>
              <tr className="proposed"><td>{e.modelName}</td><td>{e.rSquared.toFixed(3)}</td><td>{e.mae.toFixed(2)}</td><td>{e.rmse.toFixed(2)}</td></tr>
              <tr><td>{e.baselineName}</td><td>{e.baselineRSquared.toFixed(3)}</td><td>{e.baselineMae.toFixed(2)}</td><td>{e.baselineRmse.toFixed(2)}</td></tr>
            </tbody>
          </table></div>
          <p className="footnote">Errors are measured in {e.quantityUnit}, not rupees or profit. These values describe sales prediction; they do not establish revenue lift.</p>
        </section>

        <div className="evaluation-setup">
          <section className="card"><div className="eyebrow">EVALUATION SETUP</div><h2>How the model was evaluated</h2>
            <dl className="evaluation-details">
              <div><dt>Prediction target</dt><dd>{e.predictionTarget}</dd></div>
              <div><dt>Training observations</dt><dd>{e.trainingRows}</dd></div>
              <div><dt>Test observations</dt><dd>{e.testRows} across {e.testDates} dates</dd></div>
              <div><dt>Training period</dt><dd>{e.trainingPeriod}</dd></div>
              <div><dt>Testing period</dt><dd>{e.testingPeriod}</dd></div>
            </dl><p>{e.validationMethod}</p>
          </section>
        </div>
        <footer><span>MarginOS · Model evaluation</span><span>Model performance summary</span></footer>
      </div>
    </div>
  );
}
