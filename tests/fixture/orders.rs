pub struct BlankOrder;

pub fn submit_order(order: &str, save_order: fn(&str)) -> Result<(), BlankOrder> {
    if order.trim().is_empty() {
        return Err(BlankOrder);
    }
    save_order(order);
    Ok(())
}
