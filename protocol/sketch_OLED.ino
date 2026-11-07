//基础配置-----------------------------------------
/*
使用u8g2显示数据
图形显示器：OpenJumper 12864 OLED
设备核心：SSD1306
*/
//ESP32上的默认硬件I2C引脚为SDA：21，SCL：22。
#include <Arduino.h>

#include <U8g2lib.h>

#ifdef U8X8_HAVE_HW_I2C

#include <Wire.h>

#endif
#define rst  2
unsigned char serialinData[9] = {}; // 从串口读取的数据
uint8_t Battery; // 电池电量
uint8_t Voltage; // 电压
uint8_t Voltage2; // 电压
U8G2_SSD1306_128X32_UNIVISION_F_SW_I2C u8g2(U8G2_R0, /* clock=*/ 05, /* data=*/ 04, /* reset=*/ U8X8_PIN_NONE);
//udp通讯配置-----------------------------------------
#include <WiFi.h>  
#include <WiFiUdp.h>  
const char* ssid = "shapan";    // WiFi ssid
const char* password = "1029384756";   //WiFi password 
IPAddress staticIP(192, 168, 10, 54);  // 静态IP配置  
IPAddress gateway(192, 168, 10, 1);  // 静态网关
IPAddress subnet(255, 255, 255, 0);  // 静态子网掩码 
IPAddress dns(8, 8, 8, 8);   // 静态dns
IPAddress ComputerIP(192, 168, 10, 255);   // 返回ip
unsigned int localUdpPort = 8008;  // 本地UDP端口  
WiFiUDP udp;       //注册udp


void setup()
{
     Serial.begin(115200);   //串口初始化
     u8g2.begin();
     u8g2.enableUTF8Print();
   
    // 设置静态IP  
     WiFi.config(staticIP, gateway, subnet,dns);  
     WiFi.begin(ssid, password);  
    while (WiFi.status() != WL_CONNECTED) {  
    delay(500);  
    Serial.print(".");  
  }  
  Serial.println("");  
  Serial.println("WiFi connected");  
  Serial.print("IP address: ");  
  Serial.println(WiFi.localIP());  
  udp.begin(localUdpPort);  
}

void loop()
{


  int packetSize = udp.parsePacket();  
  if (packetSize) {  
    char packetBuffer[255];  // 缓冲区用于存储接收到的数据  
    int len = udp.read(packetBuffer, 255);  
    if (len > 0) {  
      packetBuffer[len] = 0;  
      Serial.print("Received UDP packet: ");  
      Serial.println(packetBuffer);  
  
      Serial.print(" from ");  
      if(len==9)
      {
         for (int i = 0; i < len; i++) {  
        Serial.print(packetBuffer[i], DEC);  
        serialinData[i]=packetBuffer[i];
      }
      datas();
     

      }
     
    }  
  } 
}



// 下面是接收部分

#define DATA_FIRST 0xAA     //帧头
#define DATA_SECOND 0x01   //地址码
#define DATA_LAST 0xBB     //帧尾
//AA   01    00     01     77    FF     00    00    BB
//头  地址   空    百分比  电压1  电压2   空    空    尾


void datas()
{  
        if (serialinData[0] != DATA_FIRST)  //头
        {
            // 未收到合理的起始字节         
            return;
        }
        if (serialinData[1] != DATA_SECOND)  //地址
        {
            // 未收到合理的第二字节
            return;
        }
        if (serialinData[8] != DATA_LAST)   //尾
        {
            // 未收到合理的结束字节
            return;
        }
            // 灯光置位-----------------------------------------------------------------------------------------------------     
              // 电池百分比
            Battery = serialinData[3];
            // 电压
            Voltage = serialinData[4];
             // 电压2
            Voltage2 = serialinData[5];

              set_OLED();

              // 返回数据-----------------------------------------------------------------------------------------------------     
            udp.beginPacket(ComputerIP,8009);
            udp.write(reinterpret_cast<const uint8_t*>(serialinData),9);//把数据写入发送缓冲区
            udp.endPacket();//发送数据
      

   
}

void set_OLED()
{

  int Battery2 = map(Battery, 1, 100, 1, 70); // 电池数值映射
  
  char str[50];
  itoa(Battery, str, 10);
 
  u8g2.setFont(u8g2_font_victoriabold8_8r);// 设置字母字体
  u8g2.clearBuffer();
  u8g2.clearDisplay();
  u8g2.drawFrame(0,0,70,32);
  u8g2.drawBox(70,8,5,16);
  u8g2.drawBox(0,0,Battery2,32);
  delay(10);

  int Vol=Voltage+Voltage2;
  char str2[50];
  itoa(Vol, str2, 10);

  u8g2.setCursor(85, 15);
  u8g2.print(strcat(str2, "V"));
  u8g2.setCursor(85, 30);
  u8g2.print(strcat(str, "%"));
  u8g2.sendBuffer();
  

}