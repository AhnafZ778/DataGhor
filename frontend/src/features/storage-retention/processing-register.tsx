"use client";

import { useState } from "react";
import { request, requestNoContent } from "@/components/api";
import { Feedback, Field, Panel, useAction, useRead } from "@/components/feature";

const route = "/storage-retention/processing-register";
const fields = {
  activity: "Activity", purpose: "Purpose", legal_basis: "Legal basis", data_categories: "Data categories",
  source: "Sources", recipients: "Recipients", retention_policy: "Retention policy", safeguards: "Safeguards",
  transfer_safeguards: "Transfer safeguards and destinations", automated_decisions: "Automated decisions",
};

type Row = Record<keyof typeof fields, string> & { id: string; closed_at: string | null };

export function ProcessingRegister() {
  const [offset, setOffset] = useState(0);
  const [editing, setEditing] = useState<Row>();
  const result = useRead<Row[]>(route + "?offset=" + offset, true);
  const action = useAction(result.reload);

  return <Panel title="Processing register">
    <p>Record the company’s processing activities and publish a new version when its policy changes.</p>
    <Feedback {...action} />
    <Feedback loading={result.loading} error={result.error} />
    <details open={editing ? true : undefined}>
      <summary>{editing ? "Revise " + editing.activity : "Add processing activity"}</summary>
      <form className="data-form cols" key={editing?.id ?? "new"} onSubmit={(event) => {
        event.preventDefault();
        const form = event.currentTarget;
        const data = Object.fromEntries(new FormData(form));
        void action.run(async () => {
          await request(route, { method: "POST", body: JSON.stringify({ ...data, supersedes: editing?.id }) });
          setEditing(undefined);
          form.reset();
        }, "Register entry saved.");
      }}>
        {Object.entries(fields).map(([name, title]) => <Field key={name} label={title}>
          <textarea name={name} minLength={2} maxLength={500} required defaultValue={editing?.[name as keyof typeof fields]} />
        </Field>)}
        <div className="row-actions"><button className="data-button" disabled={action.busy}>Save entry</button>
          {editing && <button type="button" className="data-button secondary" onClick={() => setEditing(undefined)}>Cancel revision</button>}
        </div>
      </form>
    </details>
    <a className="data-link secondary" href={"/api/v1" + route + "?offset=" + offset} download="processing-register.json">Download this page</a>
    {result.data?.map((row) => <details key={row.id} className="feature-row">
      <summary>{row.activity} · {row.closed_at ? "Closed" : "Active"}</summary>
      <dl>{Object.entries(fields).slice(1).map(([name, title]) => <div key={name}>
        <dt>{title}</dt><dd>{row[name as keyof typeof fields]}</dd>
      </div>)}</dl>
      {!row.closed_at && <div className="row-actions">
        <button className="data-button secondary" type="button" onClick={() => setEditing(row)}>Revise entry</button>
        <button className="data-button secondary" type="button" disabled={action.busy}
          onClick={() => void action.run(() => requestNoContent(route + "/" + row.id + "/close", { method: "POST" }), "Entry closed.")}>Close entry</button>
      </div>}
    </details>)}
    {(offset > 0 || result.data?.length === 100) && <div className="row-actions">
      <button className="data-button secondary" disabled={!offset || result.loading} onClick={() => setOffset(offset - 100)}>Previous entries</button>
      <button className="data-button secondary" disabled={result.data?.length !== 100 || result.loading} onClick={() => setOffset(offset + 100)}>Next entries</button>
    </div>}
  </Panel>;
}
