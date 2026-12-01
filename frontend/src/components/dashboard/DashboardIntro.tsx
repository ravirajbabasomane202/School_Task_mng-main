import { useState } from 'react';
import MyKeyResponsibilities from '../keyResponsibilities/MyKeyResponsibilities';
import { useAppSelector } from '../../store/hooks';

/** Served from /public so the crisp vector version of the org chart (scales without blur). */
export const ORG_CHART_SRC = '/AIS_Organization_Chart.svg';

/**
 * Shared introductory area for every role's dashboard, in this exact order:
 * 1. organization hierarchy image, 2. welcome message, 3. Key Responsibilities,
 * 4. "School Status And Leadership Control" heading, 5. its description.
 * The role-specific buttons and Master View content render after it.
 */
function DashboardIntro() {
  const name = useAppSelector((state) => state.auth.user?.name);
  const [imageFailed, setImageFailed] = useState(false);

  return (
    <div data-testid="dashboard-intro">
      {imageFailed ? null : (
        <img
          alt="Adhira International School organization hierarchy"
          className="block h-auto w-full max-w-4xl mx-auto"
          data-testid="org-chart-image"
          onError={() => setImageFailed(true)}
          src={ORG_CHART_SRC}
        />
      )}

      <div className="mt-5 border-l-4 border-[#C9A227] pl-4">
        <h1 className="text-base font-extrabold tracking-tight text-[#0C2A5B] sm:text-lg">
          Welcome Back{name ? `, ${name}` : ''}!
        </h1>
        <p className="mt-1 max-w-3xl text-xs leading-5 text-[#5B6E8C] sm:text-sm">
          Here&apos;s your dashboard overview. Stay informed about your responsibilities, tasks, and school activities.
        </p>
      </div>

      <MyKeyResponsibilities />

      <div className="mt-8">
        <h2 className="text-xl font-extrabold tracking-tight text-[#0C2A5B] sm:text-2xl">
          School Status And Leadership Control
        </h2>
        <div aria-hidden="true" className="mt-2 h-1 w-16 rounded-full bg-[#C9A227]" />
        <p className="mt-2 max-w-3xl text-sm leading-6 text-[#5B6E8C]">
          Review task health, staff productivity, approvals, and active alerts from one chairman dashboard.
        </p>
      </div>
    </div>
  );
}

export default DashboardIntro;
