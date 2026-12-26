pub fn dispatch(items: u32) -> u32 {
    if items == 0 {
        return 0;
    }
    if items > 32 {
        return reject();
    }
    crate::queue::enqueue(items)
}

fn reject() -> u32 {
    0
}
