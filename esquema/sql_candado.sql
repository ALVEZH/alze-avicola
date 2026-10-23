-- ===================================================================
-- Candado de costo
--
-- Mientras este encendido, el sistema NO puede usar una llave de API
-- aunque alguien la configure. Nace ENCENDIDO: apagarlo es una decision
-- consciente que queda en la auditoria, no un descuido.
-- ===================================================================
INSERT INTO app.configuracion
  (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,orden)
VALUES
 ('modelo.solo_suscripcion','Interpretación','Candado: solo la suscripción, nunca facturar',
  'Encendido, el sistema se niega a usar una llave de API aunque esté configurada: solo lee sobre la suscripción, que no genera factura nueva. Apagarlo permite el cobro por uso y queda registrado en la auditoría',
  NULL,'true','booleano','root',TRUE,0)
ON CONFLICT (clave) DO NOTHING;

-- Que quede en null, no en 'true': asi sigue al valor por omision.
UPDATE app.configuracion SET valor=NULL
 WHERE clave='modelo.solo_suscripcion' AND valor='true';
