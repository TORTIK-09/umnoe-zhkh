import logo from './assets/mudry-nadzor-logo.webp';
import mark from './assets/mudry-nadzor-mark.png';
import './brand.css';

export function Brand() {
  return (
    <div className="domovoy-brand" role="img" aria-label="Мудрый надзор">
      <img className="brand-signature" src={logo} width={640} height={214} alt="" />
      <img className="brand-mark" src={mark} width={96} height={96} alt="" />
    </div>
  );
}
