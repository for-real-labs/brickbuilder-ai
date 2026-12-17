import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import posthog from 'posthog-js';
import './GenerationExamples.css';

const examples = [
  { name: 'Red Mustang', id: '84167665-0dc7-4088-a76f-96007dc98373', asset: 'red-mustang', pieces: '1,326', dimensions: '14.4 × 34.7 × 10.3 cm', price: '$112.10' },
  { name: 'Lakehouse', id: 'ae910b6e-6854-49a8-978b-1a50ec737eff', asset: 'lakehouse', pieces: '478', dimensions: '32.6 × 24.6 × 15.8 cm', price: '$73.69' },
  { name: 'Tiger', id: '126a7995-3bfe-4744-8008-c9eb39d386f5', asset: 'tiger', pieces: '1,989', dimensions: '20 × 48 × 14.4 cm', price: '$188.03' },
];

function ModelLoop({ asset, reducedMotion }: { asset: string; reducedMotion: boolean }) {
  const [failed, setFailed] = useState(false);
  const poster = `/examples/${asset}.jpg`;
  return <div className="generation-example-preview" aria-hidden="true">
    <img className="generation-example-poster" src={poster} alt="" loading="lazy" width="640" height="640" />
    {!reducedMotion && !failed && <video src={`/examples/${asset}.mp4`} poster={poster} autoPlay muted loop playsInline
      preload="metadata" disablePictureInPicture onError={() => setFailed(true)} />}
  </div>;
}

export function GenerationExamples({ onView }: { onView: () => void }) {
  const [reducedMotion, setReducedMotion] = useState(true);
  useEffect(() => {
    const media = window.matchMedia?.('(prefers-reduced-motion: reduce)');
    const update = () => setReducedMotion(media?.matches ?? false);
    update();
    media?.addEventListener?.('change', update);
    return () => media?.removeEventListener?.('change', update);
  }, []);
  return <section className="generation-examples" aria-labelledby="generation-examples-title">
    <h2 id="generation-examples-title">See what you can build</h2>
    <ul>
      {examples.map(({ name, id, asset, pieces, dimensions, price }) => <li key={id}>
        <Link to={`/?id=${id}`} className="generation-example-card" aria-label={`View model: ${name}`} onClick={() => {
          posthog.capture('generation_subscription_example_clicked', { generation_id: id });
          onView();
        }}>
          <div className="generation-example-details">
            <h3>{name}</h3>
            <p>{pieces} pieces</p>
            <p>{dimensions}</p>
            <p className="generation-example-price">{price} <span>before shipping</span></p>
            <span className="generation-example-view">View model</span>
          </div>
          <ModelLoop asset={asset} reducedMotion={reducedMotion} />
        </Link>
      </li>)}
    </ul>
  </section>;
}
