BEGIN READ ONLY;
SET LOCAL statement_timeout='10s';
SELECT json_build_object(
'database',current_database(),'readOnly',current_setting('transaction_read_only'),
'columns',(SELECT json_agg(row_to_json(c) ORDER BY c.table_name,c.ordinal_position) FROM (SELECT table_name,column_name,ordinal_position,data_type,udt_name,is_nullable,column_default FROM information_schema.columns WHERE table_schema='public' AND table_name LIKE 'yy_%')c),
'constraints',(SELECT json_agg(row_to_json(c) ORDER BY c.table_name,c.name) FROM (SELECT r.relname table_name,c.conname name,c.contype type,pg_get_constraintdef(c.oid) definition FROM pg_constraint c JOIN pg_class r ON r.oid=c.conrelid JOIN pg_namespace n ON n.oid=r.relnamespace WHERE n.nspname='public' AND r.relname LIKE 'yy_%')c),
'indexes',(SELECT json_agg(row_to_json(c) ORDER BY c.tablename,c.indexname) FROM (SELECT tablename,indexname,indexdef FROM pg_indexes WHERE schemaname='public' AND tablename LIKE 'yy_%')c));
ROLLBACK;
