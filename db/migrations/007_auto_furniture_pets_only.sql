-- Sofas and beds found automatically watch pets only: a baby moving on a bed was reported as chewing it.
-- Zones a person drew or kept stay as they are.
update zones set subjects = '{pet}' where source = 'auto' and kind = 'furniture';
