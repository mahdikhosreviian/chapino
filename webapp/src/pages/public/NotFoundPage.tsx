import { Link } from "react-router-dom";
import { Compass, Home } from "lucide-react";

export function NotFoundPage() {
  return (
    <div className="container" style={{ maxWidth: 640, paddingBlock: 70 }}>
      <div className="panel panel-pad">
        <div className="empty-state">
          <div className="empty-state-icon">
            <Compass size={24} />
          </div>
          <div className="mono" style={{ fontSize: 42, fontWeight: 700, color: "var(--ink)" }}>
            ۴۰۴
          </div>
          <strong>این صفحه پیدا نشد</strong>
          <p>
            ممکن است نشانی را اشتباه وارد کرده باشید یا این بخش هنوز در رابط کاربری وجود نداشته باشد.
          </p>
          <div className="btn-row" style={{ justifyContent: "center", marginTop: 10 }}>
            <Link to="/" className="btn btn-primary btn-sm">
              <Home size={15} />
              صفحه اصلی
            </Link>
            <Link to="/catalog" className="btn btn-soft btn-sm">
              کاتالوگ محصولات
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
