-- Local rehearsal only. Prisma Postgres does not support custom roles.
-- Runs after padma-source.sql in the same transaction and search_path.
REVOKE ALL ON SCHEMA padma_source FROM PUBLIC;
GRANT USAGE ON SCHEMA padma_source TO padma_app, dataghor_reader;
DO $$
DECLARE tab text;
BEGIN
  FOR tab IN SELECT tablename FROM pg_tables WHERE schemaname='padma_source' LOOP
    EXECUTE format('ALTER TABLE padma_source.%I ENABLE ROW LEVEL SECURITY',tab);
    -- The app gets no access to the migration identity.
    CONTINUE WHEN tab = 'installation';
    EXECUTE format('GRANT SELECT,INSERT,UPDATE,DELETE ON padma_source.%I TO padma_app',tab);
    EXECUTE format('CREATE POLICY shop ON padma_source.%I TO padma_app USING (true) WITH CHECK (true)',tab);
  END LOOP;
END $$;
GRANT SELECT ON scan_customer_profiles TO dataghor_reader;
