use crate::ledger::reserve;

pub fn dispatch(items: u32) -> u32 {
    if items > 0 {
        return reserve(items);
    }
    0
}
