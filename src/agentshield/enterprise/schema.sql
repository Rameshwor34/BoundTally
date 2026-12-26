-- Run as the owner of a dedicated, empty AgentShield database.
CREATE TABLE IF NOT EXISTS organizations (
    tenant text PRIMARY KEY, state jsonb NOT NULL
);
-- Keep the policy in a separate column so regular ledger writes can retain its TOAST value.
-- Existing inline catalogs move on the next mutation, without changing the logical snapshot.
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS policy jsonb;
CREATE TABLE IF NOT EXISTS journal (
    tenant text REFERENCES organizations(tenant), seq bigint NOT NULL,
    event jsonb NOT NULL, previous text NOT NULL, head text NOT NULL,
    PRIMARY KEY (tenant,seq)
);
ALTER TABLE organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE organizations FORCE ROW LEVEL SECURITY;
ALTER TABLE journal ENABLE ROW LEVEL SECURITY;
ALTER TABLE journal FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS org_scope ON organizations;
CREATE POLICY org_scope ON organizations USING (tenant = current_setting('agentshield.tenant',true))
WITH CHECK (tenant = current_setting('agentshield.tenant',true));
DROP POLICY IF EXISTS journal_scope ON journal;
CREATE POLICY journal_scope ON journal USING (tenant = current_setting('agentshield.tenant',true))
WITH CHECK (tenant = current_setting('agentshield.tenant',true));
REVOKE ALL ON organizations,journal FROM PUBLIC;
GRANT SELECT,UPDATE ON organizations TO shield_runtime;
GRANT SELECT,INSERT ON journal TO shield_runtime;
