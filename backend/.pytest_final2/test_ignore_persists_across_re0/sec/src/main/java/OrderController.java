public class OrderController {
    public Object query(String name) {
        String sql = "select * from orders where name='" + name + "'";
        return db.executeQuery(sql);
    }
}
