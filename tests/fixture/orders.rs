pub struct BlankOrder;

fn accepts_order(order: &str) -> bool {
    !order.trim().is_empty()
}

pub fn submit_order(order: &str, save_order: fn(&str)) -> Result<(), BlankOrder> {
    if !accepts_order(order) {
        return Err(BlankOrder);
    }
    save_order(order);
    Ok(())
}
