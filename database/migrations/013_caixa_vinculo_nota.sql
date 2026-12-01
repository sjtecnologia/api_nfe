-- Migração 013: ligação entre nota fiscal e lançamento de caixa
-- Data: 2026-11-27
--
-- Permite receber uma NFS-e/NF-e no fluxo de caixa sem duplicar o recebimento.
-- Aplicar com um usuário que tenha permissão de ALTER no schema public.

ALTER TABLE fluxo_caixa_lancamentos
    ADD COLUMN IF NOT EXISTS nota_tipo VARCHAR(10);

ALTER TABLE fluxo_caixa_lancamentos
    ADD COLUMN IF NOT EXISTS nota_id INTEGER;

CREATE INDEX IF NOT EXISTS idx_fluxo_caixa_nota
    ON fluxo_caixa_lancamentos (cliente_id, nota_tipo, nota_id);
