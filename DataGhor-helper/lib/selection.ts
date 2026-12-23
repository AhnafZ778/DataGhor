import { database, sourceKind } from "./db";

type Field = "full_name" | "address" | "national_id" | "email" | "city";
type Plan = { pull?:boolean; run:string|null; reference:string|null; fields:Field[]; ids:number[] };
type Row = { customer:number; revision:number; values:Partial<Record<Field,string>> };
type Saved = { customer:number; subject:string; record:string; version:number; revision:number; status:string; skipped?:boolean };
type Post = <T>(route:string,data:object)=>Promise<T>;

// The administrator can only select from this fixed set. Build the payload at the source.
const expressions:Record<Field,string> = {
  full_name:"name", address:"address", national_id:"(9000000000::bigint + id)::text", email:"email", city:"city",
};

export async function syncSelection(post:Post) {
  const plan = await post<Plan>("/work",{});
  if (!plan.run) return;
  const db = await database();
  try {
    const focus = Number(plan.reference?.slice(3));
    if (focus) {
      await db.query(`UPDATE padma_connection SET customer_id=$1
        WHERE singleton AND customer_id<>$1`, [focus]);
    }
    if (!plan.ids.length) return;
    if (!!sourceKind !== !!plan.pull) throw new Error("Source configuration mismatch");
    const pairs = plan.pull ? [] : plan.fields.map(field=>{
      if (!Object.hasOwn(expressions, field)) throw new Error("Invalid source field");
      return "'"+field+"',"+expressions[field];
    });
    // In pull mode the shop identifies changed records only. DataGhor reads the approved values.
    const projection = plan.pull ? "" : `,protection_revision AS revision,json_build_object(${pairs.join(",")}) AS values`;
    const batch = await db.query<Row>(`
      SELECT id AS customer${projection}
      FROM customers WHERE erased_at IS NULL AND id = ANY($1::int[])
      AND (sync_run IS DISTINCT FROM $2::uuid OR protection_synced < protection_revision)
      ORDER BY (id=$3) DESC, sync_checked_at NULLS FIRST, id LIMIT 40`, [plan.ids,plan.run,focus||0]);
    if (!batch.rowCount) return;
    const results = await post<Saved[]>("/batch", plan.pull
      ? {run:plan.run,ids:batch.rows.map(row=>row.customer)}
      : {run:plan.run,rows:batch.rows});
    await db.query(`UPDATE customers AS c SET subject_id=r.subject,record_id=r.record,
      record_version=r.version,sync_status=r.status,protection_synced=r.revision,
      sync_stage='policy_protected',source_linked_at=coalesce(c.source_linked_at,now()),
      sync_checked_at=now(),sync_run=$2
      FROM jsonb_to_recordset($1::jsonb) AS r(customer int,subject uuid,record uuid,version int,revision int,status text)
      WHERE c.id=r.customer AND c.erased_at IS NULL AND (c.subject_id IS NULL OR c.subject_id=r.subject)
      AND (c.record_version IS NULL OR c.record_version<=r.version)`,
      [JSON.stringify(results.filter(r=>!r.skipped)),plan.run]);
  } catch(error) {
    await post("/issue/"+plan.run,{}).catch(()=>{});
    throw error;
  }
}

export async function addDemoCustomer() {
  const db = await database();
  const cx = await db.connect();
  try {
    await cx.query("BEGIN");
    await cx.query("SELECT pg_advisory_xact_lock(4713003)");
    const result = await cx.query<{id:number}>(`
      INSERT INTO customers(id,name,city,email,address)
      SELECT n,'Demo customer '||n,'Dhaka','customer-'||n||'@padma.example','Demo block '||n||', Dhaka'
      FROM (SELECT coalesce(max(id),0)+1 AS n FROM customers) next WHERE n<=9999 RETURNING id`);
    await cx.query("COMMIT");
    return result.rows[0];
  } catch(error) {
    await cx.query("ROLLBACK");
    throw error;
  } finally { cx.release(); }
}
