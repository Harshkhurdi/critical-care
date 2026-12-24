import type { NextConfig } from "next";

const webPort = Number(process.env.CRITICALCARE_WEB_PORT ?? "3000");
const apiPort = Number(process.env.CRITICALCARE_API_PORT ?? "8765");
const apiUrl = `http://127.0.0.1:${apiPort}`;

const config: NextConfig = {
  distDir: webPort === 3000 && apiPort === 8765 ? ".next" : `.next-ports/${webPort}-${apiPort}`,
  devIndicators: false,
  experimental: { proxyClientMaxBodySize: 17 * 1024 * 1024 },
  async rewrites() {
    return [
      { source: "/backend/health", destination: `${apiUrl}/health` },
      { source: "/backend/overview", destination: `${apiUrl}/overview` },
      { source: "/backend/overview/summary", destination: `${apiUrl}/overview/summary` },
      { source: "/backend/insights", destination: `${apiUrl}/insights` },
      { source: "/backend/coverage/matrix", destination: `${apiUrl}/coverage/matrix` },
      { source: "/backend/coverage/sources", destination: `${apiUrl}/coverage/sources` },
      { source: "/backend/coverage/canaries", destination: `${apiUrl}/coverage/canaries` },
      { source: "/backend/coverage/canaries/check", destination: `${apiUrl}/coverage/canaries/check` },
      { source: "/backend/verification/jobs", destination: `${apiUrl}/verification/jobs` },
      { source: "/backend/verification/gaps", destination: `${apiUrl}/verification/gaps` },
      { source: "/backend/attachments", destination: `${apiUrl}/attachments` },
      { source: "/backend/attachments/:path*", destination: `${apiUrl}/attachments/:path*` },
      { source: "/backend/tenders/:id/evidence", destination: `${apiUrl}/tenders/:id/evidence` },
      { source: "/backend/tenders/:id/documents", destination: `${apiUrl}/tenders/:id/documents` },
      { source: "/backend/tenders/:id/review", destination: `${apiUrl}/tenders/:id/review` },
      { source: "/backend/tenders/:id/verification", destination: `${apiUrl}/tenders/:id/verification` },
      { source: "/backend/tenders/export", destination: `${apiUrl}/tenders/export` },
      { source: "/backend/tenders/search", destination: `${apiUrl}/tenders/search` },
      { source: "/backend/tenders/import", destination: `${apiUrl}/tenders/import` },
      { source: "/backend/documents/:id/download", destination: `${apiUrl}/documents/:id/download` },
      { source: "/backend/storage", destination: `${apiUrl}/storage` },
      { source: "/backend/storage/:path*", destination: `${apiUrl}/storage/:path*` },
      { source: "/backend/scans", destination: `${apiUrl}/scans` },
      { source: "/backend/scans/latest", destination: `${apiUrl}/scans/latest` },
      { source: "/backend/scans/plan", destination: `${apiUrl}/scans/plan` },
      { source: "/backend/scans/schedule", destination: `${apiUrl}/scans/schedule` },
      { source: "/backend/scans/history", destination: `${apiUrl}/scans/history` },
      { source: "/backend/scans/:id/report", destination: `${apiUrl}/scans/:id/report` },
      { source: "/backend/scans/:id/actions", destination: `${apiUrl}/scans/:id/actions` },
      { source: "/backend/assistance", destination: `${apiUrl}/assistance` },
      { source: "/backend/assistance/:id/actions", destination: `${apiUrl}/assistance/:id/actions` },
      { source: "/backend/portal-holds", destination: `${apiUrl}/portal-holds` },
      { source: "/backend/portal-holds/:host/revalidate", destination: `${apiUrl}/portal-holds/:host/revalidate` },
      { source: "/backend/portal-holds/:host/test-and-clear", destination: `${apiUrl}/portal-holds/:host/test-and-clear` },
      { source: "/backend/portal-holds/:host/assisted-session", destination: `${apiUrl}/portal-holds/:host/assisted-session` },
      { source: "/backend/portal-holds/:host/assisted-session/:id", destination: `${apiUrl}/portal-holds/:host/assisted-session/:id` },
    ];
  },
};

export default config;
