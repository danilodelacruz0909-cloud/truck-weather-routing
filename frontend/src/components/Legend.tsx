import { LEVELS, LEVEL_COLOR, LEVEL_LABEL } from '../risk';

export function Legend() {
  return (
    <div className="legend" aria-label="Map legend">
      {LEVELS.map((level) => (
        <span key={level}>
          <i style={{ background: LEVEL_COLOR[level] }} />
          {LEVEL_LABEL[level]}
        </span>
      ))}
      <span className="divider" aria-hidden />
      <span>
        <i className="truck" />
        Truck at the selected hour
      </span>
    </div>
  );
}

export function RiskRules() {
  return (
    <details className="rules">
      <summary>How risk is calculated</summary>
      <table>
        <thead>
          <tr>
            <th />
            {LEVELS.map((level) => (
              <th key={level} style={{ borderBottomColor: LEVEL_COLOR[level] }}>
                {LEVEL_LABEL[level]}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr>
            <th>Wind (mph)</th>
            <td>&lt;25</td>
            <td>25–34</td>
            <td>35–44</td>
            <td>45–54</td>
            <td>≥55</td>
          </tr>
          <tr>
            <th>Rain (in/hr)</th>
            <td>&lt;0.10</td>
            <td>0.10–0.25</td>
            <td>0.25–0.50</td>
            <td>0.50–1.00</td>
            <td>&gt;1.00</td>
          </tr>
          <tr>
            <th>Snow (in/hr)</th>
            <td>&lt;0.5</td>
            <td>0.5–1.0</td>
            <td>1.0–2.0</td>
            <td>2.0–3.0</td>
            <td>&gt;3.0</td>
          </tr>
        </tbody>
      </table>
      <ul>
        <li>A checkpoint takes the worst level of wind, rain and snow.</li>
        <li>45–54 mph wind with a load over 30,000 lb is No Travel.</li>
        <li>35–44 mph wind with a load over 40,000 lb is Severe.</li>
        <li>
          Routes are ranked by fewest No Travel miles, then Severe miles, then High miles, then average risk,
          then travel time. Average risks within 0.25 count as equal.
        </li>
      </ul>
    </details>
  );
}
