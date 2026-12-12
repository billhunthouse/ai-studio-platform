BEGIN READ ONLY;
SET LOCAL statement_timeout='5s';
SELECT json_build_object('readOnly',current_setting('transaction_read_only'),'productRows',(SELECT count(*) FROM yy_product),'orderRows',(SELECT count(*) FROM yy_order),'selectionRoundRows',(SELECT count(*) FROM yy_photo_selection_round),'slotRows',(SELECT count(*) FROM yy_booking_slot_inventory),'runtimeRoleExists',EXISTS(SELECT 1 FROM pg_roles WHERE rolname='yingyue'));
ROLLBACK;
