pub struct BlankOrder;

pub fn submit_order(order: &str, save_order: fn(&str)) {
    save_order(order);
}
