"use client";

import { useEffect, useState } from "react";
import { Panel } from "./dashboard-ui";

type Schedule = {
  frequency: "off" | "daily" | "weekly";
  mode: "quick" | "deep";
  local_time: string;
  weekday: number;
  next_due_at: string | null;
  due_waiting?: boolean;
  last_enqueued_at: string | null;
};

const date = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" });

export function ScanSchedule() {
  const [settings, setSettings] = useState<Schedule | null>(null);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    void fetch("/backend/scans/schedule", { cache: "no-store", signal: controller.signal }).then((response) => {
      if (!response.ok) throw new Error("Schedule unavailable");
      return response.json();
    }).then((schedule: Schedule) => setSettings(schedule)).catch(() => {
      if (!controller.signal.aborted) setMessage("The local scan schedule is unavailable.");
    });
    return () => controller.abort();
  }, []);

  async function save(settings: Schedule) {
    setSaving(true);
    setMessage("");
    try {
      const { frequency, mode, local_time, weekday } = settings;
      const response = await fetch("/backend/scans/schedule", {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ frequency, mode, local_time, weekday }),
      });
      if (!response.ok) throw new Error("The scan schedule could not be saved.");
      setSettings(await response.json());
      setMessage("Local scan schedule saved.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "The scan schedule could not be saved.");
    } finally {
      setSaving(false);
    }
  }

  return <Panel title="Scheduled scans" subtitle="Scans run while CriticalCare is running on this Mac.">
    {settings ? <>
      <form className="storage-form" onSubmit={(event) => { event.preventDefault(); void save(settings); }}>
        <label>Frequency<select value={settings.frequency} onChange={(event) =>
          setSettings({ ...settings, frequency: event.target.value as Schedule["frequency"] })}>
          <option value="off">Off</option><option value="daily">Daily</option><option value="weekly">Weekly</option>
        </select></label>
        <label>Scan mode<select value={settings.mode} onChange={(event) =>
          setSettings({ ...settings, mode: event.target.value as Schedule["mode"] })}>
          <option value="quick">Quick</option><option value="deep">Deep</option>
        </select></label>
        <label>Time (IST)<input type="time" required value={settings.local_time}
          onChange={(event) => setSettings({ ...settings, local_time: event.target.value })} /></label>
        {settings.frequency === "weekly" ? <label>Day of week<select value={settings.weekday}
          onChange={(event) => setSettings({ ...settings, weekday: Number(event.target.value) })}>
          {["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"].map((day, index) =>
            <option key={day} value={index}>{day}</option>)}
        </select></label> : null}
        <button className="button" type="submit" disabled={saving}>Save scan schedule</button>
      </form>
      {settings.next_due_at ? <p>Next scheduled scan {date.format(new Date(settings.next_due_at))} IST</p> : null}
      {settings.due_waiting ? <p role="status">A scheduled scan is overdue. Its slot stays pending until the local worker can start it.</p> : null}
      {settings.last_enqueued_at ? <p>Last scheduled scan queued {date.format(new Date(settings.last_enqueued_at))} IST</p> : null}
    </> : null}
    {message ? <p role="status">{message}</p> : null}
  </Panel>;
}
