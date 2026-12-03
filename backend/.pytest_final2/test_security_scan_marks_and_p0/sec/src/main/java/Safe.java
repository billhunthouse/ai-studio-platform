public class Safe {
    public Object q(Long id) {
        return db.query("select * from orders where id=?", id);
    }
}
