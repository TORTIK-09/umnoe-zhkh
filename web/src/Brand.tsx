import logo from './assets/logo-zhkh-kaliningrad.svg';
import mark from './assets/logo-zhkh-mark.svg';
import './brand.css';

export function Brand() {
  return (
    <div className="domovoy-brand" role="img" aria-label="Домовой — ЖКХ Калининградская область">
      <img className="brand-signature" src={logo} width={1796} height={755} alt="" />
      <img className="brand-mark" src={mark} width={48} height={48} alt="" />
    </div>
  );
}
